"""One line per agent run, model call and tool call (D53). Metadata only: never prompts, answers,
tool arguments, results or exception messages (an exception can quote the filing), just its type.

    analyst    model   gpt-5.4                2.1 s  ok  in=5310 cached=4096 out=88
    analyst    tool    search_filings         0.4 s  ok

Lines go to the `finsight.calls` logger and are silent until show_calls() (the workflow CLI calls it).
Non-streaming runs only: with stream=True, call_next() returns before the model has finished.
"""

import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar

from agent_framework import (
    AgentContext, ChatContext, FunctionInvocationContext, agent_middleware, chat_middleware, function_middleware,
)

log = logging.getLogger("finsight.calls")

# Only the agent layer knows the agent's name, so it leaves it here for the inner layers (and the budget).
# A ContextVar, not a global: concurrent agents each see their own value.
current_agent: ContextVar[str] = ContextVar("finsight_agent", default="?")


@contextmanager
def _line(kind: str, name: str):
    """Times the block and logs it even when it fails. Never swallows the error: that would
    turn a BudgetExceeded stop back into a running loop."""
    extra: list[str] = []
    started, status = time.monotonic(), "ok"
    try:
        yield extra
    except BaseException as e:  # Base, so a cancelled call (the hard timeout) gets its line too
        status = type(e).__name__
        raise
    finally:
        log.info("%-10s %-7s %-20s %5.1f s  %s", current_agent.get(), kind, name,
                 time.monotonic() - started, "  ".join([status, *extra]))


def model_name(context: ChatContext) -> str:
    """The deployment this call goes to. The budget uses it too, so the log and the bill always agree."""
    return (context.options or {}).get("model") or getattr(context.client, "model", None) or "?"


@agent_middleware
async def log_agent(context: AgentContext, call_next) -> None:
    token = current_agent.set(context.agent.name or "?")
    try:
        with _line("agent", "(whole run)"):
            await call_next()
    finally:
        current_agent.reset(token)


@chat_middleware
async def log_model(context: ChatContext, call_next) -> None:
    with _line("model", model_name(context)) as extra:
        await call_next()
        if usage := getattr(context.result, "usage_details", None):
            extra.append(f"in={usage.get('input_token_count') or 0} "
                         f"cached={usage.get('cache_read_input_token_count') or 0} "
                         f"out={usage.get('output_token_count') or 0}")


@function_middleware
async def log_tool(context: FunctionInvocationContext, call_next) -> None:
    with _line("tool", context.function.name):
        await call_next()


# Put these first in an agent's middleware list: outermost, so they also see calls that a later one stops.
CALL_LOG = [log_agent, log_model, log_tool]


def show_calls() -> None:
    """Print the lines to stderr. Only our logger, so Azure's and httpx's own INFO logs stay quiet."""
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False
