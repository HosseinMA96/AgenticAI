"""Week 4 · Step 11 📘: what the prompt cache saves, and one line that breaks it (book 4.12).

The real analyst answers one real question twice:
  1. as it is
  2. with the current time as the first line of its system prompt, refreshed on every model call

Azure can only reuse a prompt from the start up to the first difference, so a change on line 1
makes everything after it full price. Paid: roughly 10-15¢ in total.

    uv run python lessons/w4_step11_prompt_cache.py
    uv run python lessons/w4_step11_prompt_cache.py --show   # also saves every prompt, annotated
"""

import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

from agent_framework import ChatContext, chat_middleware

from finsight.agents.analyst import ask, build_analyst
from finsight.config import MAIN_MODEL
from finsight.pricing import PRICES, cost_usd

OUT = Path(__file__).parent / "_out" / "w4_step11"

DOC = "ADOBE_2017_10K"
QUESTION = ("What is the FY2017 operating cash flow ratio for Adobe? Operating cash flow ratio is defined as: "
            "cash from operations / total current liabilities. Round your answer to two decimal places.")


@chat_middleware
async def clock_on_line_one(context: ChatContext, call_next) -> None:
    """The "helpful" idea that breaks the cache: tell the model the exact time."""
    prompt = context.options["instructions"]
    # A new dict: the tool loop reuses the old one, and we don't want the clock lines to pile up.
    context.options = {**context.options, "instructions": f"Current time: {datetime.now():%H:%M:%S.%f}\n{prompt}"}
    await call_next()


def sections(context: ChatContext) -> list[tuple[str, str]]:
    """Everything our code hands to MAF for this call, as (title, text) pieces."""
    options = context.options
    parts = [("INSTRUCTIONS", str(options.get("instructions")))]
    # MAF adds additionalProperties just before sending, so add it here too, or call 1 looks different.
    parts += [(f"TOOL {t.name}", f"{t.description}\n{json.dumps(t.parameters() | {'additionalProperties': False})}")
              for t in options.get("tools") or []]
    if schema := options.get("response_format"):
        parts.append(("ANSWER SCHEMA", json.dumps(schema.model_json_schema())))
    for m in context.messages:
        for c in m.contents:
            body = {"text": lambda: c.text, "function_call": lambda: f"{c.name}({c.arguments})",
                    "function_result": lambda: str(c.result)}.get(c.type, lambda: "(not shown)")()
            parts.append((f"MESSAGE {m.role} / {c.type}", body))
    return parts


def annotate(title: str, prompts: list[list[tuple[str, str]]], calls: list[dict]) -> str:
    """One readable file: each call's bill, then its prompt with a note on every section."""
    out = [f"# {title}", "Lines starting with `>>>` are notes, not part of the prompt. Section sizes are estimates "
           "(4 characters per token); the bills use Azure's own counts. Sections are what we hand to MAF; the order "
           "on the wire may differ."]
    for n, (prompt, u) in enumerate(zip(prompts, calls), 1):
        before = prompts[n - 2] if n > 1 else []
        cached = u.get("cache_read_input_token_count") or 0
        out.append(f"\n{'=' * 100}\n# CALL {n}: {cost_usd(MAIN_MODEL, u) * 100:.2f}¢\n>>> {breakdown(u)}\n"
                   f">>> cached: {cached:,} of {u['input_token_count']:,} input tokens")
        if n > 1 and calls[n - 2]["input_token_count"] < 1024:
            out.append(">>> The last call was under 1,024 tokens, Azure's documented minimum, so it left nothing to reuse.")
        unbroken = True  # is everything so far identical to the last call?
        for i, (name, body) in enumerate(prompt):
            same = i < len(before) and before[i] == (name, body)
            if same:
                note = "SAME as last call, and so is everything above: the cache can match it" if unbroken else \
                       "SAME as last call, but something above CHANGED: the cache can't reach it"
            else:
                note = "CHANGED since last call: matching stops here" if i < len(before) else "NEW in this call"
                unbroken = False
            out.append(f"\n## {name}\n>>> about {len(body) // 4:,} tokens. {note}\n{body}")
    return "\n".join(out) + "\n"


def breakdown(u: dict) -> str:
    """This call's bill: each token type at its own price."""
    cached = u.get("cache_read_input_token_count") or 0
    counts = (u["input_token_count"] - cached, cached, u["output_token_count"])
    return "  +  ".join(f"{name} {n:,} = {n * price / 10_000:.3f}¢"  # price is $ per 1M tokens
                        for name, n, price in zip(("new", "cached", "output"), counts, PRICES[MAIN_MODEL]))


async def run(title: str, file: str, *extra) -> None:
    calls: list[dict] = []
    prompts: list[list[tuple[str, str]]] = []

    @chat_middleware
    async def record(context: ChatContext, call_next) -> None:
        prompt = sections(context)  # before the call, so the reply isn't in it
        await call_next()
        calls.append(dict(context.result.usage_details))
        prompts.append(prompt)

    response = await ask(build_analyst(middleware=[*extra, record]), DOC, QUESTION)
    print(f"\n{title}\n  {'call':>4} {'input':>8} {'cached':>8} {'share':>6} {'cost':>7}")
    for n, u in enumerate(calls, 1):
        tokens, cached = u["input_token_count"], u.get("cache_read_input_token_count") or 0
        print(f"  {n:>4} {tokens:>8,} {cached:>8,} {cached / tokens:>6.0%} {cost_usd(MAIN_MODEL, u) * 100:>6.2f}¢")
    tokens = sum(u["input_token_count"] for u in calls)
    cached = sum(u.get("cache_read_input_token_count") or 0 for u in calls)
    if "--show" in sys.argv:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / file).write_text(annotate(title, prompts, calls))
        print(f"  prompts: {OUT / file}")
    print(f"  {'all':>4} {tokens:>8,} {cached:>8,} {cached / tokens:>6.0%} "
          f"{sum(cost_usd(MAIN_MODEL, u) for u in calls) * 100:>6.2f}¢   answer: {response.value.value}")


async def main() -> None:
    await run("1. The analyst as it is", "1_normal.md")
    await run("2. The current time on line 1", "2_time_on_line_1.md", clock_on_line_one)


if __name__ == "__main__":
    asyncio.run(main())
