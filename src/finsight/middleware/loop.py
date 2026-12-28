"""Loop guard: catch an agent that keeps asking for what it already has (D59, lesson w4_step10).

A loop costs more every turn, because the model re-reads the whole conversation on each call. Two checks:
- same call: the same tool with the same arguments isn't run again;
- same result: a big result it has already seen is replaced by one line (e.g. a reworded search, same pages).
After MAX_REPEATS turns with a repeat, its tools are taken away, so it must answer with what it has.

The memory belongs to one agent run: the Verifier opening the Analyst's page is its job, not a loop.
Non-streaming runs only, like the call log: a streamed run isn't guarded, but every other limit still applies.
"""

import hashlib
import json
from contextvars import ContextVar
from dataclasses import dataclass, field

from agent_framework import (
    AgentContext, ChatContext, Content, FunctionInvocationContext, agent_middleware, chat_middleware,
    function_middleware,
)

from finsight.config import MAX_REPEATS
from finsight.middleware.log import current_agent, log

# Small results are cheap to read again, and can match by chance: two different sums can both be 0.83.
_BIG = 1000  # characters

# "error:" matters: evidence.py uses it to know that this call showed the model no page. The earlier one still counts.
SAME_CALL = "error: not run, you already made this exact call. Use the earlier result, or try something different."
SAME_RESULT = "error: this returned exactly what an earlier call returned. Use that result, or try something different."


@dataclass
class _Run:
    calls: set[str] = field(default_factory=set)
    results: set[str] = field(default_factory=set)
    turn: int = 0
    # Turns, not calls: several repeats in one turn happen before the model has seen a single refusal.
    repeat_turns: set[int] = field(default_factory=set)


_run: ContextVar[_Run | None] = ContextVar("finsight_loop", default=None)


def _call_key(context: FunctionInvocationContext) -> str:
    args = context.arguments
    args = args.model_dump() if hasattr(args, "model_dump") else dict(args)
    return json.dumps([context.function.name, args], sort_keys=True, default=str)


def _result_key(result) -> str | None:
    """A fingerprint of a big result, or None for a small one."""
    items = result if isinstance(result, list) else [result]
    # uri holds an image's data
    parts = [f"{c.type}:{c.text or c.uri or ''}" if isinstance(c, Content) else str(c) for c in items]
    text = "\n".join(parts)
    return hashlib.sha256(text.encode()).hexdigest() if len(text) >= _BIG else None


def _repeat(run: _Run, context: FunctionInvocationContext, kind: str, message: str) -> None:
    run.repeat_turns.add(run.turn)
    log.info("%-10s %-7s %-20s same %s", current_agent.get(), "REPEAT", context.function.name, kind)
    context.result = message


@agent_middleware
async def fresh_memory(context: AgentContext, call_next) -> None:
    token = _run.set(_Run())
    try:
        await call_next()
    finally:
        _run.reset(token)


@chat_middleware
async def take_tools_away(context: ChatContext, call_next) -> None:
    if run := _run.get():
        run.turn += 1
        if len(run.repeat_turns) >= MAX_REPEATS:
            log.info("%-10s %-7s after %d repeats", current_agent.get(), "NO TOOLS", len(run.repeat_turns))
            context.options = {**(context.options or {}), "tool_choice": "none"}  # as MAF does at its own limits
    await call_next()


@function_middleware
async def no_repeats(context: FunctionInvocationContext, call_next) -> None:
    run = _run.get()
    if run is None:
        return await call_next()
    call = _call_key(context)
    if call in run.calls:
        return _repeat(run, context, "call", SAME_CALL)
    run.calls.add(call)  # before running it, so a twin in the same turn is caught too
    try:
        await call_next()
    except BaseException:
        run.calls.discard(call)  # it crashed (e.g. the network), so trying again is fair
        raise
    result = _result_key(context.result)
    if result in run.results:
        return _repeat(run, context, "result", SAME_RESULT)
    if result:
        run.results.add(result)


LOOP_GUARD = [fresh_memory, take_tools_away, no_repeats]
