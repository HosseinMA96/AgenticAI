"""Week 4 · Step 18 📘: rolling summary: a cheap model rewrites the old messages as a short text (book 4.12).

Same question and one-search-at-a-time rule as steps 12-14. Everything except the newest tool call and its
result is replaced by a summary, and the next summary includes the last one ("rolling"). 3 runs each:
  A. MAF's SummarizationStrategy with its own prompt ("no more than five sentences")
  B. the same, with our prompt: keep the question, every figure and its page
Compare with step 14: save_note was right 3 of 3. Paid: roughly 45¢.

    uv run python lessons/w4_step18_rolling_summary.py
"""

import asyncio

from agent_framework import SummarizationStrategy

from finsight.config import CHEAP_MODEL
from finsight.llm import get_client
from finsight.pricing import cost_usd
from w4_step12_truncation import run

OUR_PROMPT = """Summarize this conversation so that the work can continue without the original messages.
- Start with the user's question, copied word for word, including the filing name.
- Then list every figure that could help answer it: copied exactly, with its name, year, unit and page number.
- Then list what was searched and what was not found.
- Keep everything from an earlier summary. Never calculate, round or guess a figure."""


class Recorder:
    """Passes the call on to the cheap model, and keeps its text and token counts so we can read them."""

    def __init__(self) -> None:
        self.client, self.summaries, self.usage = get_client(CHEAP_MODEL), [], []

    async def get_response(self, messages, **kwargs):
        r = await self.client.get_response(messages, **kwargs)
        self.summaries.append(r.text)
        self.usage.append(dict(r.usage_details))
        return r


async def one(title: str, prompt: str | None) -> str:
    recorder = Recorder()
    # MAF counts messages, not tokens. More than 3 (question, call, result) means a second search came back.
    strategy = SummarizationStrategy(client=recorder, target_count=2, threshold=1, prompt=prompt)
    text = await run(title, strategy)
    cents = sum(cost_usd(CHEAP_MODEL, u) for u in recorder.usage) * 100
    parts = [f"  summary {n}: {s}" for n, s in enumerate(recorder.summaries, 1)]
    return "\n".join([text, f"  + {len(parts)} summaries by {CHEAP_MODEL}, {cents:.2f}¢", *parts])


async def main() -> None:
    three = asyncio.Semaphore(3)  # more at once hits gpt-5.4's rate limit

    async def limited(title: str, prompt: str | None) -> str:
        async with three:
            return await one(title, prompt)

    runs = [limited(f"{name}{n}. {title}", prompt) for name, title, prompt in
            (("A", "MAF's prompt", None), ("B", "Our prompt", OUR_PROMPT)) for n in (1, 2, 3)]
    for text in await asyncio.gather(*runs):
        print(text)


if __name__ == "__main__":
    asyncio.run(main())
