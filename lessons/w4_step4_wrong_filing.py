"""Week 4 · Step 4 📘: an argument can have the right type and still be wrong (book 4.9).

The user asks about Adobe's 2017 filing. The "model" is a stub that asks for whatever we tell it to;
the search tool and the PDFs are real and local. No Azure calls.
"""

import asyncio

from agent_framework import (
    Agent, BaseChatClient, ChatMiddlewareLayer, ChatResponse, Content, FunctionInvocationContext,
    FunctionInvocationLayer, Message, function_middleware,
)

from finsight.tools.filings import search_filing_text

ASKED_ABOUT = "ADOBE_2017_10K"


class StubModel(FunctionInvocationLayer, ChatMiddlewareLayer, BaseChatClient):
    """Searches the filing it was given once, then repeats what came back."""

    def __init__(self, doc_name) -> None:
        super().__init__()
        self.doc_name = doc_name

    async def _inner_get_response(self, *, messages, stream, options, **kwargs):
        results = [c.result for m in messages for c in m.contents if c.type == "function_result"]
        content = (Content.from_text(str(results[-1])) if results else
                   Content.from_function_call(call_id="c1", name="search_filing_text", arguments={
                       "doc_name": self.doc_name, "query": "consolidated balance sheets total current liabilities"}))
        return ChatResponse(messages=[Message(role="assistant", contents=[content])])


@function_middleware
async def right_filing_only(context: FunctionInvocationContext, call_next) -> None:
    doc_name = context.arguments["doc_name"]
    if doc_name != ASKED_ABOUT:
        context.result = f"Blocked: the question is about {ASKED_ABOUT}, not {doc_name}."
        return  # no call_next(), so nothing is searched
    await call_next()


def key_line(text: str) -> str:
    """The balance sheet row and its numbers, or the whole message if there is none."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    at = next((i for i, line in enumerate(lines) if line.lower().startswith("total current liabilities")), None)
    return text[:200] if at is None else " ".join(lines[at:at + 3])


async def ask(title: str, doc_name, middleware: list) -> None:
    agent = Agent(client=StubModel(doc_name), name="demo", tools=[search_filing_text], middleware=middleware)
    answer = (await agent.run(f"Total current liabilities in {ASKED_ABOUT}?")).text
    print(f"\n{title}\n  model asked for: {doc_name!r}\n  got: {key_line(answer)}")


async def main() -> None:
    await ask("1. Wrong type", ["ADOBE_2017_10K"], [])
    await ask("2. Right type, wrong year", "ADOBE_2016_10K", [])
    await ask("3. Wrong year, with a check", "ADOBE_2016_10K", [right_filing_only])
    await ask("4. Right year, with a check", "ADOBE_2017_10K", [right_filing_only])


if __name__ == "__main__":
    asyncio.run(main())
