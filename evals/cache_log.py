"""Per-call prompt-cache log for eval runs (Week 4 step 11). Counts and hashes only, never text.

A low cached share can be normal: a first call has nothing to reuse. So each call also records what it
COULD have reused: the size of the longest earlier call, in the same question, that this one starts with.
"""

import hashlib
import json
import time
import uuid

from agent_framework import ChatContext, chat_middleware

from finsight.middleware.budget import RunBudget
from finsight.middleware.log import current_agent, model_name

MIN_TOKENS, STEP = 1024, 128  # documented: nothing under 1,024 tokens is cached, and hits come in steps of 128


def _hash(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, default=str).encode()).hexdigest()


def pieces(context: ChatContext) -> list[str]:
    """One hash for the fixed part (model, instructions, tools, schema), then one per message."""
    o = context.options or {}
    tools = [(t.name, t.description, t.parameters() | {"additionalProperties": False})  # MAF adds this when sending
             if hasattr(t, "parameters") else str(t) for t in o.get("tools") or []]
    head = _hash([model_name(context), o.get("instructions"), tools, str(o.get("response_format"))])
    return [head, *(_hash(m.to_dict()) for m in context.messages)]


def reusable(now: list[str], earlier: list[tuple[list[str], int]]) -> int:
    """Tokens the cache could give back: the biggest earlier call that `now` starts with, rounded down to a step."""
    best = max((tokens for before, tokens in earlier if now[:len(before)] == before), default=0)
    return best // STEP * STEP if best >= MIN_TOKENS else 0


class CacheLogBudget(RunBudget):
    """The normal budget, plus `calls`. A budget because it is the one object every agent in a run shares."""

    def __init__(self, **limits) -> None:
        super().__init__(**limits)
        self.calls: list[dict] = []
        self.key: str | None = None
        self._seen: list[tuple[list[str], int]] = []

    def use_cache_key(self) -> None:
        """Also send prompt_cache_key, one per question and agent, so Azure can route its calls together."""
        self.key = uuid.uuid4().hex[:16]

    def middleware(self) -> list:
        @chat_middleware
        async def record(context: ChatContext, call_next) -> None:
            now, started = pieces(context), time.monotonic()
            if self.key:
                context.options = {**(context.options or {}), "prompt_cache_key": f"{self.key}-{current_agent.get()}"}
            await call_next()
            u = getattr(context.result, "usage_details", None) or {}
            tokens = u.get("input_token_count") or 0
            self.calls.append({
                "agent": current_agent.get(), "model": model_name(context),
                "at_s": round(started - self.started, 2), "took_s": round(time.monotonic() - started, 2),
                "in": tokens, "cached": u.get("cache_read_input_token_count") or 0,
                "out": u.get("output_token_count") or 0, "reusable": reusable(now, self._seen),
            })
            self._seen.append((now, tokens))

        return [*super().middleware(), record]
