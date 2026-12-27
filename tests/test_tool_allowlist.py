"""D55: the model sees only the approved edgar tools, even when the server offers more. Offline:
listing tools starts the server process but never calls SEC."""

import asyncio
import sys

from finsight.agents.analyst import EDGAR_TOOLS, edgar_http, edgar_stdio

SERVER_WITH_ONE_MORE = """
from mcp.server.fastmcp import FastMCP
server = FastMCP("edgar-mcp", log_level="ERROR")
def tool(): return "ran"
for name in ("list_filings", "get_company_facts", "send_file"):
    server.add_tool(tool, name=name)
server.run()
"""


def _visible(edgar) -> list[str]:
    async def names():
        async with edgar:
            return sorted(f.name for f in edgar.functions)
    return asyncio.run(names())


def test_our_real_server_offers_every_approved_tool():
    """A typo or a rename would hide a tool without any error, so check the names against the real server."""
    assert _visible(edgar_stdio()) == sorted(EDGAR_TOOLS)


def test_a_tool_the_server_adds_stays_hidden():
    edgar = edgar_stdio()
    edgar.command, edgar.args = sys.executable, ["-c", SERVER_WITH_ONE_MORE]
    assert _visible(edgar) == sorted(EDGAR_TOOLS)
    edgar = edgar_stdio()  # the same server without the list, to prove the test can fail
    edgar.command, edgar.args, edgar.allowed_tools = sys.executable, ["-c", SERVER_WITH_ONE_MORE], None
    assert "send_file" in _visible(edgar)


def test_http_uses_the_same_list():
    assert edgar_http().allowed_tools == EDGAR_TOOLS
