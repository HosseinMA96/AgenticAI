"""Week 4 · Step 15 📘: a guard that makes the agent take notes (book 4.9).

Step 14 only ASKED the agent to save its figures. Here it has the save_note tool but no instruction to use
it, so it may forget. Same question, same masking, 3 runs each:
  A. nothing enforces a note
  B. a new search is refused until the last one has a note
Paid: roughly 25-30¢.

    uv run python lessons/w4_step15_note_guard.py
"""

import asyncio

from agent_framework import FunctionInvocationContext, function_middleware

from w4_step12_truncation import run
from w4_step14_save_note import mask_old_pages, save_note

REFUSAL = ("Not run: first call save_note for each figure you need from your last search. "
           "If it had nothing useful, save the note 'nothing useful'.")


def note_guard():
    """One per run: it remembers whether the last search still needs a note."""
    needs_note = False

    @function_middleware
    async def notes_before_search(context: FunctionInvocationContext, call_next) -> None:
        nonlocal needs_note
        name = context.function.name
        if name == "search_filings" and needs_note:
            context.result = REFUSAL  # the model reads this as the tool's answer
            return  # no call_next(), so the search doesn't run
        await call_next()  # if this raises, needs_note stays as it was
        if name == "search_filings":
            needs_note = True
        elif name == "save_note":
            needs_note = False

    return notes_before_search


async def main() -> None:
    three = asyncio.Semaphore(3)  # more at once hits gpt-5.4's rate limit

    async def one(title: str, **kw) -> str:
        async with three:
            return await run(title, mask_old_pages, tools=(save_note,), **kw)

    a = [one(f"A{n}. No guard") for n in (1, 2, 3)]
    b = [one(f"B{n}. Guard", middleware=(note_guard(),)) for n in (1, 2, 3)]
    for text in await asyncio.gather(*a, *b):
        print(text)


if __name__ == "__main__":
    asyncio.run(main())
