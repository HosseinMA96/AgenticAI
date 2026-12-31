"""Week 4 · Step 16 📘: a guard that checks the numbers in a note against the page (book 4.9).

Step 15 made the agent take notes, but any note would do. Here every number in a note must be printed on the
page it names. Part 1 feeds the check good and bad notes (free). Part 2 runs the real agent with both guards,
3 times, to see that honest notes get through (paid, roughly 7-10¢).

    uv run python lessons/w4_step16_number_guard.py
    uv run python lessons/w4_step16_number_guard.py --agent
"""

import asyncio
import re
import sys

from agent_framework import FunctionInvocationContext, function_middleware

from finsight.tools.filings import load_pages
from w4_step12_truncation import run
from w4_step14_save_note import mask_old_pages, save_note
from w4_step15_note_guard import note_guard


def numbers(text: str) -> set[str]:
    """Whole numbers as printed, without commas: "$2,912,853" -> "2912853". Whole, so 912,853 doesn't match it."""
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def problem_with(fact: str, page: int, doc_name: str) -> str | None:
    """None if every number in the note is on the page. Years are skipped: they are usually just the label."""
    pages = load_pages(doc_name)
    if not 1 <= page <= len(pages):
        return f"there is no page {page}"
    claimed = {n for n in numbers(fact) if not re.fullmatch(r"(19|20)\d\d", n)}
    missing = claimed - numbers(pages[page - 1])
    return f"{', '.join(sorted(missing))} is not on page {page}" if missing else None


def number_guard():
    """One per run. Put it BEFORE note_guard: a note refused here must not count as a note there."""
    doc_name = None

    @function_middleware
    async def numbers_on_page(context: FunctionInvocationContext, call_next) -> None:
        nonlocal doc_name
        args = dict(context.arguments)
        if context.function.name == "search_filings":
            doc_name = args["doc_name"]  # so we know which filing the next note is about
        elif context.function.name == "save_note" and doc_name:
            if problem := problem_with(args["fact"], args["page"], doc_name):
                context.result = f"Not run: {problem}. Copy the figure exactly as printed, and check the page number."
                return
        await call_next()

    return numbers_on_page


NOTES = [  # (what kind of note, fact, page)
    ("correct", "Cash from operations, 2017: $2,912,853 (in thousands)", 61),
    ("invented (step 13)", "Cash from operations, 2017: 2,402,054 (in thousands)", 61),
    ("two digits swapped", "Cash from operations, 2017: 2,921,853 (in thousands)", 61),
    ("first digit missing", "Cash from operations, 2017: 912,853 (in thousands)", 61),
    ("wrong page", "Cash from operations, 2017: 2,912,853 (in thousands)", 57),
    ("nothing to save", "nothing useful", 34),
    ("rounded", "Cash from operations, 2017: $2.9 billion", 61),
    ("2016's figure, called 2017", "Cash from operations, 2017: 2,199,728 (in thousands)", 61),
]


async def main() -> None:
    for kind, fact, page in NOTES:
        problem = problem_with(fact, page, "ADOBE_2017_10K")
        print(f"{'❌ refused' if problem else '✅ saved  '}  {kind:<27} {problem or ''}")
    if "--agent" in sys.argv:
        for text in await asyncio.gather(*(
            run(f"{n}. Both guards", mask_old_pages, tools=(save_note,), middleware=(number_guard(), note_guard()))
            for n in (1, 2, 3)
        )):
            print(text)


if __name__ == "__main__":
    asyncio.run(main())
