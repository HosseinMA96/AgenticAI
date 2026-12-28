"""Week 4 · Step 10 📘: an agent stuck on one tool call (book 4.9, Ch 7).

The "model" is a stub that makes the same search again and again. The search tool, the PDF and our
tool-loop limits (D5) are real. No Azure calls; the cost is an estimate from the text it was sent.

    uv run python lessons/w4_step10_loop.py
"""

import asyncio
import json

from agent_framework import (
    Agent, BaseChatClient, ChatMiddlewareLayer, ChatResponse, Content, FunctionInvocationContext,
    FunctionInvocationLayer, Message, function_middleware,
)

from finsight.config import MAIN_MODEL, MAX_DURATION_SECONDS, MAX_FUNCTION_CALLS, MAX_ITERATIONS
from finsight.pricing import cost_usd
from finsight.tools.filings import search_filing_text

SAME_CALL = {"doc_name": "ADOBE_2017_10K", "query": "total current liabilities"}
REFUSAL = "Not run: you already made this exact call. Use the earlier result, or try something different."


class StuckModel(FunctionInvocationLayer, ChatMiddlewareLayer, BaseChatClient):
    def __init__(self, listens: bool) -> None:
        super().__init__()
        self.function_invocation_configuration.update(  # the same limits get_client() sets
            max_iterations=MAX_ITERATIONS, max_function_calls=MAX_FUNCTION_CALLS,
            max_duration_seconds=MAX_DURATION_SECONDS)
        self.listens, self.sent = listens, []  # sent: characters of tool results re-read on each model call

    async def _inner_get_response(self, *, messages, stream, options, **kwargs):
        results = [str(c.result) for m in messages for c in m.contents if c.type == "function_result"]
        self.sent.append(sum(map(len, results)))
        told_off = bool(results) and results[-1] == REFUSAL
        if options.get("tool_choice") == "none" or (self.listens and told_off):
            content = Content.from_text("(answers)")
        else:
            content = Content.from_function_call(call_id=f"c{len(self.sent)}", name="search_filing_text",
                                                 arguments=SAME_CALL)
        return ChatResponse(messages=[Message(role="assistant", contents=[content])])


def make_guard():
    """One guard per run: it remembers the calls already made."""
    seen: set[str] = set()

    @function_middleware
    async def no_repeats(context: FunctionInvocationContext, call_next) -> None:
        call = json.dumps([context.function.name, dict(context.arguments)], sort_keys=True, default=str)
        if call in seen:
            context.result = REFUSAL
            return  # no call_next(), so the search doesn't run again
        seen.add(call)
        await call_next()

    return no_repeats


async def ask(title: str, *, listens: bool, guard: bool) -> None:
    ran = 0

    @function_middleware
    async def count_real_runs(context: FunctionInvocationContext, call_next) -> None:
        nonlocal ran
        ran += 1
        await call_next()

    model = StuckModel(listens)
    middleware = [*([make_guard()] if guard else []), count_real_runs]  # after the guard: refused calls don't count
    await Agent(client=model, name="demo", tools=[search_filing_text], middleware=middleware).run("Current liabilities?")
    tokens = [chars // 4 for chars in model.sent]  # rough rule: 4 characters per token
    usd = cost_usd(MAIN_MODEL, {"input_token_count": sum(tokens)})
    print(f"\n{title}\n  model calls: {len(tokens)}, searches run: {ran}\n"
          f"  tokens of search results read per model call: {tokens}\n"
          f"  estimated input cost: {usd * 100:.1f}¢ (no caching)")


async def main() -> None:
    await ask("1. Our limits only", listens=False, guard=False)
    await ask("2. Refuse the repeat, and the model listens", listens=True, guard=True)
    await ask("3. Refuse the repeat, and the model ignores it", listens=False, guard=True)


if __name__ == "__main__":
    asyncio.run(main())
