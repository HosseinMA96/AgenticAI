"""Week 4 · Step 2 📘: middleware that blocks a bad tool call (book 4.9). The tool never runs; the model gets our message."""

import asyncio
from agent_framework import Agent, FunctionInvocationContext, function_middleware
from finsight.llm import get_client


def read_page(page: int) -> str:
    """Read one page of the filing."""
    print(f"  TOOL RAN: page {page}")
    return f"Page {page}: revenue was $10M."


@function_middleware
async def block_bad_pages(context: FunctionInvocationContext, call_next) -> None:
    page = context.arguments["page"]
    if page < 1:
        print(f"  BLOCKED: page {page}")
        context.result = "Blocked: page must be 1 or higher."  # the model sees this instead
        return  # no call_next(), so the tool never runs
    await call_next()


async def main():
    agent = Agent(client=get_client(), name="demo", tools=[read_page], middleware=[block_bad_pages],
                  instructions="Call read_page with exactly the page the user gives. Don't retry with another page.")
    for page in (5, -3):
        print(f"\nAsk for page {page}")
        print("  ANSWER:", (await agent.run(f"What does page {page} say?")).text)

asyncio.run(main())
