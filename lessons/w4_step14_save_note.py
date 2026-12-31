"""Week 4 · Step 14 📘: save facts through a tool, so they survive masking (book 4.7, 4.12).

Step 13: with the Answer schema on, the model can't write free-text notes, so its figures vanish with the
pages. A tool call isn't bound by the schema. Same question, same masking, 3 runs each:
  A. no way to save anything
  B. a save_note tool
Paid: roughly 30-40¢.

    uv run python lessons/w4_step14_save_note.py
"""

import asyncio
import re
from typing import Annotated

from agent_framework import Content, Message
from pydantic import Field

from w4_step12_truncation import run

RULE = ("\n\nOnly your newest search result stays in this conversation; older ones are removed. "
        "Save every figure you will need with save_note before you search again.")


def save_note(
    fact: Annotated[str, Field(description="One figure, copied exactly, with its name, year and unit.")],
    page: Annotated[int, Field(description="The page it is on.")],
) -> str:
    """Save a figure you found. Notes are never removed from the conversation."""
    return "Saved."  # nothing to store: the call itself, with the fact in it, stays in the conversation


async def mask_old_pages(messages: list[Message]) -> bool:
    """Like step 13, but keeps the newest PAGES, not the newest result. Otherwise saving one note
    would remove the page before a second figure could be copied from it."""
    page_results = [i for i, m in enumerate(messages) if m.contents and m.contents[0].type == "function_result"
                    and "[page " in str(m.contents[0].result)]
    for i in page_results[:-1]:
        old = messages[i].contents[0]
        pages = ", ".join(re.findall(r"\[page (\d+)\]", str(old.result)))
        note = f"[Removed to save space. You already read pages {pages}. Search again if you need the text.]"
        messages[i] = Message(role="tool", contents=[Content.from_function_result(call_id=old.call_id, result=note)])
    return len(page_results) > 1


async def main() -> None:
    three = asyncio.Semaphore(3)  # more at once hits gpt-5.4's rate limit

    async def one(title: str, **kw) -> str:
        async with three:
            return await run(title, mask_old_pages, **kw)

    b = [one(f"B{n}. With save_note", extra_rule=RULE, tools=(save_note,)) for n in (1, 2, 3)]
    a = [one(f"A{n}. Masking only") for n in (1, 2, 3)]
    for text in await asyncio.gather(*a, *b):
        print(text)


if __name__ == "__main__":
    asyncio.run(main())
