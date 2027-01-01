"""Week 4 · Step 17 📘: a guard for notes without numbers: exact quotes, checked in code (book 4.9).

The agent words the fact freely, but must copy its evidence. Code checks that each quote is on its page;
whether the quotes SUPPORT the fact is a question of meaning, and stays with the Verifier.
Part 1 checks good and bad notes (free). Part 2 runs the real agent 3 times (paid, roughly 10-15¢).

    uv run python lessons/w4_step17_quote_guard.py
    uv run python lessons/w4_step17_quote_guard.py --agent
    uv run python lessons/w4_step17_quote_guard.py --kinds    # does the agent pick the other two kinds? 5-10¢
    uv run python lessons/w4_step17_quote_guard.py --kinds inferred    # only that question
"""

import asyncio
import re
import sys
import unicodedata
from difflib import SequenceMatcher
from typing import Annotated, Literal

from agent_framework import FunctionInvocationContext, function_middleware
from pydantic import BaseModel, Field

from finsight.tools.filings import load_pages
from w4_step12_truncation import run
from w4_step14_save_note import mask_old_pages
from w4_step15_note_guard import note_guard

DOC, CVS = "BOEING_2022_10K", "CVSHEALTH_2022_10K"
QUESTION = f"Filing: {DOC}\n\nQuestion: What production rate changes is Boeing forecasting for FY2023?"
KINDS = {  # questions that should lead to a note of each other kind
    "inferred": f"Filing: {CVS}\n\nQuestion: Is CVS Health a capital-intensive business based on FY2022 data?",
    "not_found": f"Filing: {DOC}\n\nQuestion: What is the list price of one 737-8 airplane?",  # not in the filing
}
MIN_WORDS = 4  # shorter "quotes" are on almost any page, unless they contain a figure


class Quote(BaseModel):
    quote: str = Field(description="One short sentence or phrase, copied exactly as printed.")
    page: int = Field(description="The page it is on.")


def save_note(
    fact: Annotated[str, Field(description="What you learned, in your own words.")],
    kind: Annotated[Literal["stated", "inferred", "not_found"], Field(description=(
        "stated: the quote says it directly. inferred: you conclude it from the quotes. "
        "not_found: the pages don't have what you looked for; leave evidence empty."))],
    evidence: list[Quote],
) -> str:
    """Save what you found, with its evidence. Notes are never removed from the conversation."""
    return "Saved."


def words(text: str) -> list[str]:
    """Only the words and numbers: line breaks, capitals, punctuation and hyphenation don't matter."""
    text = text.replace("\\n", "\n")  # gpt-5.4-nano sometimes writes a line break as the two characters \ and n
    text = re.sub(r"-\s*\n\s*", "", unicodedata.normalize("NFKC", text).lower())
    return re.findall(r"\d[\d,]*(?:\.\d+)?|\w+", re.sub(r"['’]", "", text))


def has_figure(quote: list[str]) -> bool:
    """A label of 2+ words with a figure, like "total revenues 322,467". Years and day numbers don't count."""
    labels = [w for w in quote if not w[0].isdigit()]
    figures = [w for w in quote if w[0].isdigit() and not re.fullmatch(r"(19|20)\d\d|\d\d?", w)]
    return len(labels) >= 2 and bool(figures)


def quote_problem(quote: str, page: int, doc_name: str) -> str | None:
    pages = load_pages(doc_name)
    if not 1 <= page <= len(pages):
        return f"there is no page {page}"
    q, p = words(quote), words(pages[page - 1])
    if len(q) < MIN_WORDS and not has_figure(q):
        return f"the quote '{quote}' is too short to check; use at least {MIN_WORDS} words, or a label with its figure"
    windows = [p[i:i + len(q)] for i in range(max(1, len(p) - len(q) + 1))]
    if q in windows:
        return None
    # Similarity only helps the refusal, it never accepts: adding "not" barely lowers the score.
    closest = max(windows, key=lambda w: SequenceMatcher(None, q, w, autojunk=False).ratio())
    return f"that quote is not on page {page}. The closest text there is: '{' '.join(closest)}'"


def note_problem(kind: str, evidence: list[dict], doc_name: str) -> str | None:
    if kind != "not_found" and not evidence:
        return f"a note of kind '{kind}' needs at least one quote"
    return next((p for e in evidence if (p := quote_problem(e["quote"], e["page"], doc_name))), None)


def quote_guard():
    """One per run. Before note_guard, so a refused note doesn't count as a note there."""
    doc_name = None

    @function_middleware
    async def quotes_on_page(context: FunctionInvocationContext, call_next) -> None:
        nonlocal doc_name
        args = dict(context.arguments)
        if context.function.name == "search_filings":
            doc_name = args["doc_name"]
        elif context.function.name == "save_note" and doc_name:
            evidence = [e if isinstance(e, dict) else e.model_dump() for e in args["evidence"]]
            if problem := note_problem(args["kind"], evidence, doc_name):
                context.result = f"Not run: {problem}. Copy the quote exactly as printed."
                return
        await call_next()

    return quotes_on_page


RATES = "We plan to gradually increase 737 production rates based on market demand"
LOW = "The 787 program is currently producing at low rates"
NOTES = [  # (what kind of note, kind, evidence)
    ("exact quote", "stated", [(RATES, 9)]),
    ("other capitals, line breaks", "stated", [(RATES.upper().replace(" ", "\n"), 9)]),
    ("reworded quote", "stated", [("Boeing will slowly raise 737 output as demand allows", 9)]),
    ("'not' added", "stated", [(RATES.replace("plan to", "plan not to"), 9)]),
    ("right quote, wrong page", "stated", [(RATES, 10)]),
    ("too short", "stated", [("production rates", 9)]),
    ("short, with its figure", "stated", [("Total revenues 322,467", 108)]),
    ("short, figure changed", "stated", [("Total revenues 322,476", 108)]),
    ("short, figure of 2021", "stated", [("Total revenues 292,111", 108)]),
    ("short, only a year", "stated", [("as of 2022", 108)]),
    ("inferred, both quotes real", "inferred", [(RATES, 9), (LOW, 9)]),
    ("inferred, one quote invented", "inferred", [(RATES, 9), ("Airlines are cancelling their 737 orders", 9)]),
    ("inferred, no quotes", "inferred", []),
    ("not found", "not_found", []),
]


async def main() -> None:
    for name, kind, evidence in NOTES:
        doc = CVS if any(p == 108 for _, p in evidence) else DOC
        problem = note_problem(kind, [{"quote": q, "page": p} for q, p in evidence], doc)
        print(f"{'❌ refused' if problem else '✅ saved  '}  {name:<29} {problem or ''}")
    if "--agent" in sys.argv:
        for text in await asyncio.gather(*(
            run(f"{n}. Quote guard and note guard", mask_old_pages, question=QUESTION, tools=(save_note,),
                middleware=(quote_guard(), note_guard()))
            for n in (1, 2, 3)
        )):
            print(text)
    if "--kinds" in sys.argv:
        for text in await asyncio.gather(*(
            run(f"Hoping for '{kind}'", mask_old_pages, question=question, tools=(save_note,),
                middleware=(quote_guard(), note_guard()))
            for kind, question in KINDS.items() if kind in sys.argv or not KINDS.keys() & set(sys.argv)
        )):
            print(text)


if __name__ == "__main__":
    asyncio.run(main())
