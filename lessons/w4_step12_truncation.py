"""Week 4 · Step 12 📘: truncation, the simplest compaction, and what it throws away (book 4.12).

The real analyst answers one question that needs two pages, searching one at a time. Three runs:
  1. no compaction
  2. MAF's truncation with its defaults: drop the oldest messages first
  3. the same, but the user's question is protected
The limit is set far too low on purpose, so we see it bite. Paid: roughly 10-20¢.

    uv run python lessons/w4_step12_truncation.py
"""

import asyncio

from agent_framework import EXCLUDED_KEY, CharacterEstimatorTokenizer, ChatContext, TruncationStrategy, chat_middleware

from finsight.agents.analyst import build_analyst
from finsight.config import MAIN_MODEL
from finsight.models import Answer
from finsight.pricing import cost_usd

QUESTION = ("Filing: ADOBE_2017_10K\n\nQuestion: What is the FY2017 operating cash flow ratio for Adobe? Operating cash "
            "flow ratio is defined as: cash from operations / total current liabilities. Round to two decimal places.")
TOKENIZER = CharacterEstimatorTokenizer()  # MAF's rough count: 4 characters per token


def label(message) -> str:
    """A short name for one message."""
    c = message.contents[0]
    if c.type == "function_call":
        return f"call:{c.name}({c.arguments[-45:-2]})" if c.name == "search_filings" else f"call:{c.name}"
    if c.type == "function_result":
        text = str(c.result)
        return "PAGES" + ",".join(p.split("]")[0] for p in text.split("[page ")[1:]) if "[page " in text else "result"
    return "QUESTION" if message.role == "user" else c.type


class Watch:
    """Runs the real strategy (or none), then notes what the model will and won't see."""

    def __init__(self, strategy=None) -> None:
        self.strategy, self.views = strategy, []

    async def __call__(self, messages) -> bool:
        changed = await self.strategy(messages) if self.strategy else False
        out = lambda m: m.additional_properties.get(EXCLUDED_KEY, False)
        self.views.append(([label(m) for m in messages if not out(m)], [label(m) for m in messages if out(m)]))
        return changed


async def run(title: str, strategy=None) -> str:
    watch, calls = Watch(strategy), []

    @chat_middleware
    async def record(context: ChatContext, call_next) -> None:
        await call_next()
        calls.append(dict(context.result.usage_details))

    agent = build_analyst(middleware=[record])
    agent.compaction_strategy, agent.tokenizer = watch, TOKENIZER
    try:
        # One tool call per turn: two searches at once would be one group, kept or dropped together.
        r = await agent.run(QUESTION, options={"response_format": Answer, "allow_multiple_tool_calls": False})
        answer = f"{r.value.value}  (found={r.value.found})  {r.value.answer}"
    except Exception as e:
        answer = f"{type(e).__name__}: {str(e)[:200]}"
    lines = [f"\n{title}"]
    for n, ((kept, dropped), u) in enumerate(zip(watch.views, calls), 1):
        lines += [f"  call {n}: {u['input_token_count']:,} tokens, {u.get('cache_read_input_token_count') or 0:,} cached",
                  f"     sees:    {' | '.join(kept)}", *([f"     dropped: {' | '.join(d for d in dropped if not d.startswith('call:'))}"] if dropped else [])]
    # A last call with an invalid answer raises before we see its usage, so it's missing here.
    lines.append(f"  → {len(calls)} calls, {sum(cost_usd(MAIN_MODEL, u) for u in calls) * 100:.2f}¢, answer: {answer}")
    return "\n".join(lines)


async def main() -> None:
    limit = {"max_n": 3500, "compact_to": 3000, "tokenizer": TOKENIZER}
    for text in await asyncio.gather(
        run("1. No compaction"),
        run("2. Truncation, MAF defaults", TruncationStrategy(**limit)),
        run("3. Truncation, question protected", TruncationStrategy(**limit, preserve_first_user_group=True)),
    ):
        print(text)


if __name__ == "__main__":
    asyncio.run(main())
