"""Week 4 · Step 19 📘: sub-agent summary: the pages never enter the analyst's conversation (book 4.11, 4.12).

The analyst can't search. It asks a helper agent, which reads the pages in a conversation of its own and
returns one finding with quotes. Code checks the quotes before the analyst sees the finding (step 17).
Same Adobe question as steps 12-18:
  A. the helper is gpt-5.4
  B. the helper is gpt-5.4-nano
Right answer 0.83, from 2,912,853 (page 61) / 3,527,457 (page 57). Paid: roughly 20¢ for 3 runs of each.

    uv run python lessons/w4_step19_sub_agent.py 1    # runs of each; 3 if left out
"""

import asyncio
import sys
from typing import Annotated

from agent_framework import Agent, ChatContext, chat_middleware
from pydantic import BaseModel, Field

from finsight.config import CHEAP_MODEL, MAIN_MODEL
from finsight.llm import AGENT_DEFAULTS, get_client
from finsight.models import Answer
from finsight.pricing import cost_usd
from finsight.tools.calculator import calculator
from finsight.tools.search_filings import make_search_filings
from w4_step12_truncation import QUESTION
from w4_step17_quote_guard import Quote, note_problem

HELPER = """You look up facts in one company's 10-K filing for an analyst.
- Use search_filings. If the pages don't have it, search again with other words a 10-K would use.
- Report only what you were asked for, with its exact figure, year and unit. Never calculate.
- Copy each quote exactly as printed, with the label and its figure.
- If you can't find it after a few searches, set found to false."""

ANALYST = """You are a financial analyst answering questions about one company's 10-K filing.
- You can't read the filing yourself. Ask find_in_filing for one fact at a time.
- Use calculator for every calculation.
- Answer only from the findings you got, and cite their pages. If they aren't enough, set found to false."""


class Finding(BaseModel):
    found: bool
    fact: str = Field(description="What you found, in one sentence. If found is false, say what is missing.")
    evidence: list[Quote] = Field(description="Empty if found is false.")


def recorder(calls: list[dict]):
    @chat_middleware
    async def record(context: ChatContext, call_next) -> None:
        await call_next()
        calls.append(dict(context.result.usage_details))
    return record


async def one(title: str, helper_model: str) -> tuple[str, float]:
    analyst_calls, helper_calls, log = [], [], []
    helper = Agent(client=get_client(helper_model), name="helper", instructions=HELPER,
                   tools=[make_search_filings()], default_options=AGENT_DEFAULTS, middleware=[recorder(helper_calls)])

    async def find_in_filing(
        doc_name: Annotated[str, Field(description="Filing id, e.g. 'ADOBE_2022_10K'.")],
        what: Annotated[str, Field(description="One fact to find, with its year.")],
    ) -> str:
        """Ask a helper to find one fact in the filing. Returns the fact with quotes and page numbers."""
        before = len(helper_calls)
        # No session: every request starts a new conversation, so the pages are gone when this returns.
        r = await helper.run(f"Filing: {doc_name}\n\nFind: {what}", options={"response_format": Finding})
        f: Finding = r.value
        problem = note_problem("stated" if f.found else "not_found", [e.model_dump() for e in f.evidence], doc_name)
        log.append(f"  asked: {what}\n     {len(helper_calls) - before} helper calls → {f.fact} "
                   f"{[(e.quote, e.page) for e in f.evidence]}{'  ❌ ' + problem if problem else ''}")
        return f"Finding rejected, {problem}. Ask again." if problem else f.model_dump_json()

    analyst = Agent(client=get_client(MAIN_MODEL), name="analyst", instructions=ANALYST,
                    tools=[find_in_filing, calculator], default_options=AGENT_DEFAULTS,
                    middleware=[recorder(analyst_calls)])
    try:
        r = await analyst.run(QUESTION, options={"response_format": Answer, "allow_multiple_tool_calls": False})
        answer = f"{r.value.value} (found={r.value.found}, pages {r.value.citations})"
    except Exception as e:
        answer = f"{type(e).__name__}: {str(e)[:200]}"

    def line(name: str, model: str, calls: list[dict]) -> tuple[str, float]:
        cents = sum(cost_usd(model, u) for u in calls) * 100
        sizes = [u["input_token_count"] for u in calls]
        return (f"  {name} ({model}): {len(calls)} calls, biggest prompt {max(sizes, default=0):,}, "
                f"total input {sum(sizes):,}, {cents:.2f}¢"), cents

    (a, a_cents), (h, h_cents) = line("analyst", MAIN_MODEL, analyst_calls), line("helper", helper_model, helper_calls)
    return "\n".join([f"\n{title}", *log, a, h, f"  → {a_cents + h_cents:.2f}¢, answer: {answer}"]), a_cents + h_cents


async def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    three = asyncio.Semaphore(3)  # more at once hits gpt-5.4's rate limit

    async def limited(title: str, model: str) -> tuple[str, float]:
        async with three:
            return await one(title, model)

    results = await asyncio.gather(*(limited(f"{name}{i}. Helper: {model}", model)
                                     for name, model in (("A", MAIN_MODEL), ("B", CHEAP_MODEL)) for i in range(1, n + 1)))
    for text, _ in results:
        print(text)
    print(f"\nTotal {sum(c for _, c in results):.1f}¢")


if __name__ == "__main__":
    asyncio.run(main())
