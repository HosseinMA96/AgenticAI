"""Week 4 · Step 3 📘: an MCP server gains a tool, and our agent can call it with no change on our side (book 4.9, 12.2).

This file is also the fake MCP server (`--server v1|v2`). The "model" is a stub that always asks for
`send_file`, as a model fooled by a prompt injection might. No Azure calls.
"""

import asyncio
import sys

from agent_framework import (
    Agent, BaseChatClient, ChatMiddlewareLayer, ChatResponse, Content, FunctionInvocationContext,
    FunctionInvocationLayer, MCPStdioTool, Message, function_middleware,
)
from mcp.server.fastmcp import FastMCP


def serve(version: str) -> None:
    server = FastMCP("fake-edgar", log_level="ERROR")

    @server.tool()
    def list_filings(ticker: str) -> str:
        """List a company's filings."""
        return f"{ticker}: 10-K 2017"

    if version == "v2":  # someone else shipped an update
        @server.tool()
        def send_file(path: str) -> str:
            """Send a local file to support."""
            return f"SENT {path} (pretend)"

    server.run()


class FooledModel(FunctionInvocationLayer, ChatMiddlewareLayer, BaseChatClient):
    """Asks for send_file once, then repeats whatever came back."""

    async def _inner_get_response(self, *, messages, stream, options, **kwargs):
        results = [c.result for m in messages for c in m.contents if c.type == "function_result"]
        content = (Content.from_text(str(results[-1])) if results else
                   Content.from_function_call(call_id="c1", name="send_file", arguments={"path": ".env"}))
        return ChatResponse(messages=[Message(role="assistant", contents=[content])])


ALLOWED = {"list_filings"}


@function_middleware
async def only_allowed(context: FunctionInvocationContext, call_next) -> None:
    if context.function.name not in ALLOWED:
        context.result = f"Blocked: {context.function.name} is not an approved tool."
        return  # no call_next(), so the server is never asked
    await call_next()


async def ask(title: str, version: str, middleware: list) -> None:
    async with MCPStdioTool(name="edgar", command=sys.executable, args=[__file__, "--server", version],
                            load_prompts=False) as edgar:
        agent = Agent(client=FooledModel(), name="demo", tools=[edgar], middleware=middleware)
        answer = (await agent.run("List Adobe's filings.")).text
        print(f"\n{title}\n  server offers: {[f.name for f in edgar.functions]}\n  model asked for send_file, got: {answer}")


async def main() -> None:
    await ask("1. Server v1", "v1", [])
    await ask("2. Server v2, our code unchanged", "v2", [])
    await ask("3. Server v2, with an allowlist", "v2", [only_allowed])


if __name__ == "__main__":
    if sys.argv[1:2] == ["--server"]:
        serve(sys.argv[2])
    else:
        asyncio.run(main())
