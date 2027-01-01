"""Which pages did the agent actually read in this run? (D30, defence B)

Poisoned memory made the agent cite p77 without ever reading it (lesson w2_step6).
Code can check that: a citation is only valid if a tool returned that page this run.
"""

import json
import re

from agent_framework import AgentResponse

_PAGE = re.compile(r"\[page (\d+)\]")  # how search_filings labels each page it returns


def _text(result) -> str:
    # Text mode returns a str; image mode a list of Content ("[page N]" text + PNG).
    if isinstance(result, list):
        return "\n".join(getattr(c, "text", None) or "" for c in result)
    return str(result or "")


def tool_log(response: AgentResponse) -> list[dict]:
    """Every tool call in order: its arguments and the pages it returned (by number, not their text).
    Tells "never found the page" from "read it and left it out" when debugging a wrong answer."""
    results = {c.call_id: _text(c.result) for m in response.messages for c in m.contents if c.type == "function_result"}
    log = []
    for m in response.messages:
        for c in m.contents:
            if c.type == "function_call":
                args = json.loads(c.arguments) if isinstance(c.arguments, str) else c.arguments
                text = results.get(c.call_id, "")
                pages = [int(p) for p in _PAGE.findall(text)]
                if c.name == "render_page" and text and not text.lower().startswith("error"):
                    pages = [int(args["page"])]
                log.append({"tool": c.name, "args": args, "pages": pages})
    return log


def retrieved_pages(response: AgentResponse) -> set[int]:
    pages: set[int] = set()
    rendered: dict[str, int] = {}  # call_id -> page
    for m in response.messages:
        for c in m.contents:
            if c.type == "function_result":
                text = _text(c.result)
                pages |= {int(p) for p in _PAGE.findall(text)}
                if text.lower().startswith("error"):  # refused (D56) or failed: asking for a page isn't reading it
                    rendered.pop(c.call_id, None)
            elif c.type == "function_call" and c.name == "render_page":
                args = json.loads(c.arguments) if isinstance(c.arguments, str) else c.arguments
                rendered[c.call_id] = int(args["page"])
    return pages | set(rendered.values())


def unread_citations(cited: list[int], response: AgentResponse) -> list[int]:
    """Cited pages that no tool returned in this run. Empty = every citation was read."""
    return sorted(set(cited) - retrieved_pages(response))
