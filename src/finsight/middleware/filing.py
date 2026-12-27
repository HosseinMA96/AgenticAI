"""Argument validation: tools may only open the filing the question is about (D56, lesson w4_step4).

Pydantic checks the type of `doc_name`; only the app knows which filing is right. A wrong one is
refused with an explanation, so the model can retry. Tools without a `doc_name` pass through.

Usage: put check_filing in the agents' middleware, and run them inside `with only_filing(doc_name):`.
"""

from contextlib import contextmanager
from contextvars import ContextVar

from agent_framework import FunctionInvocationContext, MiddlewareFailure, function_middleware

from finsight.middleware.log import current_agent, log

# A ContextVar, like current_agent: questions running at the same time each keep their own filing.
_filing: ContextVar[str | None] = ContextVar("finsight_filing", default=None)


@contextmanager
def only_filing(doc_name: str):
    token = _filing.set(doc_name)
    try:
        yield
    finally:
        _filing.reset(token)


@function_middleware
async def check_filing(context: FunctionInvocationContext, call_next) -> None:
    args = context.arguments
    asked = args.get("doc_name") if hasattr(args, "get") else getattr(args, "doc_name", None)
    if asked is None:
        return await call_next()
    expected = _filing.get()
    if expected is None:  # our wiring bug, not the model's mistake: stop instead of skipping the check
        raise MiddlewareFailure("check_filing needs to run inside only_filing(doc_name)")
    if asked != expected:
        # The refused name isn't logged: the model wrote it, so it could be any text (D51).
        log.info("%-10s %-7s %-20s wrong filing", current_agent.get(), "REFUSED", context.function.name)
        # "error:" matters: evidence.py uses it to know that no page was read.
        context.result = f"error: this question is about {expected}, not {asked}. Call again with doc_name={expected!r}."
        return
    await call_next()
