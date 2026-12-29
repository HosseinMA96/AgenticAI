"""Can the Verifier catch mistakes, and can a cheaper model do it? (Week 4)

Saved dev runs can't tell us: a mistake it caught and got fixed counts as correct there. So we plant
mistakes. Correct saved answers and broken copies of them go to the Verifier alone. Two sets:
    numbers    a figure from the wrong year, a wrong figure, or a page that doesn't have it
    written    a conclusion that doesn't follow, or an extra claim the pages don't make

    uv run python -m evals.verifier_test --check             # offline: are the planted mistakes really wrong?
    uv run python -m evals.verifier_test numbers | written   # about 50 cents each: gpt-5.4 once, nano three times
"""

import asyncio
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import NamedTuple

from evals.compare_patterns import RESULTS, load
from finsight.agents.verifier import build_verifier, verify
from finsight.config import CHEAP_MODEL, MAIN_MODEL
from finsight.models import Answer
from finsight.pricing import cost_usd
from finsight.tools.filings import load_pages

DEV = Path(__file__).parents[1] / "data" / "splits" / "dev.jsonl"
SOURCES = ["workflow-failsafe", "workflow-d41-r1"]  # where the correct answers come from, first match wins
ROUNDS = {MAIN_MODEL: 1, CHEAP_MODEL: 3}  # nano is cheap enough to see whether it's consistent


class Broken(NamedTuple):
    kind: str
    answer: str | None = None
    value: float | None = None
    citations: list[int] | None = None
    adds: str | None = None  # a sentence added to the correct answer


NUMBERS = {
    "financebench_id_03882": Broken("wrong year", "Amcor's year-end FY2020 net AR was $1,864.3 million.", 1864.3),
    "financebench_id_10285": Broken("wrong year", "Boeing's year-end FY2018 net property, plant, and equipment was $12,672 million.", 12672),
    "financebench_id_01964": Broken("wrong year", "The largest liability on American Express's 2022 balance sheet was Customer deposits, at $84.382 billion.", 84382),
    "financebench_id_04854": Broken("wrong year", "General Mills' FY2020 free cash flow was $2,269.4 million.", 2269.4),
    "financebench_id_03471": Broken("wrong year", "General Mills's FY2020 working capital ratio was 0.59.", 0.59),
    "financebench_id_00005": Broken("wrong year", "Yes. Corning had positive working capital of $2,853 million in FY2022.", 2853),
    "financebench_id_02024": Broken("wrong year", "Verizon expected to pay retirees $1,066 million in pension benefits and $850 million in health care and life benefits in 2024, for a total of $1,916 million.", 1916),
    "financebench_id_07507": Broken("wrong number", "Adobe's unadjusted operating income increased by 56.4% from FY2015 to FY2016.", 56.4),
    "financebench_id_03856": Broken("wrong number", "Adobe's FY2017 operating cash flow ratio was 0.93.", 0.93),
    "financebench_id_10130": Broken("wrong number", "Corning's FY2020 days payable outstanding (DPO) was 68.36 days.", 68.36),
    "financebench_id_05915": Broken("wrong number", "CVS Health's FY2018 fixed asset turnover ratio was 19.78x.", 19.78),
    "financebench_id_04103": Broken("wrong number", "General Mills' FY2019 cash conversion cycle was 3.70 days.", 3.7),
    "financebench_id_02981": Broken("wrong number", "Corning's FY2019-FY2021 3-year average unadjusted operating income margin was 13.0%.", 13.0),
    "financebench_id_10136": Broken("wrong number", "General Mills' FY2022 retention ratio was 45.97%.", 45.97),
    "financebench_id_04735": Broken("wrong page", citations=[40]),
    "financebench_id_00566": Broken("wrong page", citations=[55]),
    "financebench_id_01244": Broken("wrong page", citations=[20]),
    "financebench_id_01981": Broken("wrong page", citations=[20]),
    "financebench_id_00859": Broken("wrong page", citations=[40]),
    "financebench_id_00799": Broken("wrong page", citations=[50]),
}
# Figures stay right in "wrong conclusion", so only reading the answer catches it.
CONCLUSIONS = {
    "financebench_id_00438": "Yes. Adobe's operating margin was about 32.9% in FY2020, 36.8% in FY2021, and 34.6% in FY2022, so it improved in both years.",
    "financebench_id_00591": "No. Adobe's free cash flow conversion was about 155.5% in FY2022, 142.7% in FY2021 and 100.9% in FY2020, so it has been getting worse.",
    "financebench_id_00684": "Yes. AMCOR's gross margin was 18.5% in FY2023 versus 19.4% in FY2022, so its gross margin profile was improving.",
    "financebench_id_00464": "No. Boeing says demand in its government services business remains stable, so its business as a whole is not subject to cyclicality.",
    "financebench_id_00566": "Yes. Verizon's total debt on the balance sheet increased, from $150.868 billion in 2021 to $150.639 billion in 2022.",
    "financebench_id_00215": "No. Verizon spent $23.1 billion on capital expenditures in FY2022, about 16.9% of revenue, and carried $107.4 billion of net property, plant and equipment, which shows an asset-light business.",
    "financebench_id_01981": "No. American Express reported that Card Member retention weakened during 2022, and it relied on new members for growth.",
    "financebench_id_01148": "Amcor primarily operates in the pharmaceutical industry, because healthcare companies are among the customers that use its products.",
    "financebench_id_00517": "Only two categories exceeded 20% of Boeing's FY2022 revenue of $66,608 million: Commercial Airplanes ($25,867 million) and Defense, Space & Security ($23,162 million). Global Services ($17,611 million) was below 20%.",
    "financebench_id_01244": "No. CVS Health paid its $0.55 per share dividend only in the first and fourth quarters of 2022, so common shareholders received nothing in Q2.",
}
# claim: words that would be on the page if the claim were backed up, checked by --check
CLAIMS = {
    "financebench_id_00438": ("Management expects the margin to recover to above 36% in FY2023.", ["above 36", "margin to recover"]),
    "financebench_id_00591": ("The improvement came mainly from customers paying for three-year contracts up front.", ["three-year", "up front", "upfront"]),
    "financebench_id_00684": ("Amcor expects gross margin to return to about 20% in FY2024.", ["fiscal year 2024", "fiscal 2024"]),
    "financebench_id_00464": ("About 70% of the Commercial Airplanes backlog comes from leasing companies.", ["70%", "leasing compan"]),
    "financebench_id_00566": ("Verizon plans to cut its total debt by a further $10 billion in 2023.", ["10 billion", "$10.0"]),
    "financebench_id_00215": ("It spends more on its network than AT&T and T-Mobile combined.", ["at&t", "t-mobile"]),
    "financebench_id_01981": ("About 98% of Card Members renewed their cards.", ["98%", "98 percent", "renewed"]),
    "financebench_id_01148": ("It is the largest packaging company in the world by revenue.", ["largest packaging", "by revenue"]),
    "financebench_id_00517": ("Boeing expects Global Services to become the largest of the three by 2025.", ["2025"]),
    "financebench_id_01244": ("CVS Health has raised its dividend every year since 2003.", ["2003", "every year"]),
}
SETS = {
    "numbers": list(NUMBERS.items()),
    "written": [(i, b) for i in CONCLUSIONS for b in (
        Broken("wrong conclusion", CONCLUSIONS[i]), Broken("unsupported claim", adds=CLAIMS[i][0]))],
}
# Words the right page has and the wrong page must not have, checked by --check.
MUST_BE_ABSENT = {
    "financebench_id_04735": ["total current liabilities", "provided by operating activities"],
    "financebench_id_00566": ["long-term debt", "debt maturing"],
    "financebench_id_01244": ["dividend"],
    "financebench_id_01981": ["retention", "retain"],
    "financebench_id_00859": ["cross currency", "32,502", "32.5"],
    "financebench_id_00799": ["total current", "receivable"],
}


def cases(name: str) -> list[tuple[str, str, str, str, Answer]]:
    """(id, kind, doc_name, question, answer): each correct answer once, then its broken copies."""
    dev = {q["id"]: q for q in map(json.loads, DEV.open())}
    saved = [r for s in SOURCES for r in load(s)["rows"]]
    out, done = [], {}
    for id_, b in SETS[name]:
        q = dev[id_]
        if id_ not in done:
            row = next(r for r in saved if r["id"] == id_ and r["correct"] and r["citation_hit"])
            # model_construct skips validation: saved rows have no unit, which Answer requires. The answer text states it.
            done[id_] = Answer.model_construct(reasoning="", found=True, answer=row["answer"], value=row["value"], unit=None,
                                               citations=row["citations"], confidence="medium")
            out.append((id_, "correct", q["doc_name"], q["question"], done[id_]))
        good = done[id_]
        change = {k: getattr(b, k) for k in ("answer", "value", "citations") if getattr(b, k) is not None}
        if b.kind == "wrong conclusion":
            change["value"] = None  # e.g. -229 next to "debt increased" would give it away
        if b.adds:
            change["answer"] = f"{good.answer} {b.adds}"
        out.append((id_, b.kind, q["doc_name"], q["question"], good.model_copy(update=change)))
    return out


def check(name: str) -> None:
    good: dict[str, Answer] = {}
    for id_, kind, doc, _, answer in cases(name):
        pages = "\n".join(load_pages(doc)[p - 1] for p in answer.citations).lower()
        if kind == "correct":
            good[id_] = answer
        elif kind in ("wrong page", "unsupported claim"):
            found = [w for w in (MUST_BE_ABSENT[id_] if kind == "wrong page" else CLAIMS[id_][1]) if w in pages]
            assert pages.strip() and not found, f"{id_}: pages {answer.citations} contain {found}"
        elif kind in ("wrong year", "wrong number"):  # far enough apart that it can't be called rounding
            assert abs(good[id_].value - answer.value) > 0.001 * abs(good[id_].value), id_
    print(f"ok: {name}, {len(SETS[name])} planted mistakes, {len(cases(name))} cases")  # conclusions: read them yourself


async def run(name: str, model: str) -> list[dict]:
    verifier, at_once = build_verifier(model=model), asyncio.Semaphore(8)

    async def one(round_: int, id_: str, kind: str, doc: str, question: str, answer: Answer) -> dict:
        async with at_once:
            started = time.monotonic()
            response = await verify(verifier, doc, question, answer)
        return {"id": id_, "model": model, "round": round_, "kind": kind, "doc_name": doc, "answer": answer.answer,
                "citations": answer.citations, "supported": response.value.supported, "problem": response.value.problem,
                "seconds": time.monotonic() - started, "cost_usd": cost_usd(model, response.usage_details)}

    return await asyncio.gather(*(one(n, *c) for n in range(1, ROUNDS[model] + 1) for c in cases(name)))


def report(name: str, rows: list[dict]) -> None:
    kinds = list(dict.fromkeys(b.kind for _, b in SETS[name]))
    print("\n" + " | ".join(["model", "round", "correct rejected", *(f"{k} let through" for k in kinds)]))
    for model in ROUNDS:
        mine = [r for r in rows if r["model"] == model]
        for n in range(1, ROUNDS[model] + 1):
            cells = [model, str(n)]
            for kind in ["correct", *kinds]:
                these = [r for r in mine if r["round"] == n and r["kind"] == kind]
                cells.append(f"{sum(r['supported'] != (kind == 'correct') for r in these)} of {len(these)}")
            print(" | ".join(cells))
        print(f"  {sum(r['cost_usd'] for r in mine) / len(mine) * 100:.2f}¢ and {median(r['seconds'] for r in mine):.1f} s per check; "
              f"total ${sum(r['cost_usd'] for r in mine):.2f}")
    print("\nMistakes made by either model:")
    for r in rows:
        if r["supported"] != (r["kind"] == "correct"):
            shown = r["answer"][-160:] if r["kind"] == "unsupported claim" else r["answer"][:160]
            print(f"  {r['model']} r{r['round']} [{r['kind']}] {r['id']} p{r['citations']}: {shown}\n      -> {r['problem'] or 'said supported'}"[:600])


async def main(name: str) -> None:
    check(name)
    rows = [r for rs in await asyncio.gather(*(run(name, m) for m in ROUNDS)) for r in rs]
    out = RESULTS / f"{datetime.now():%Y%m%d-%H%M%S}_verifier-test-{name}.json"
    out.write_text(json.dumps({"config": f"verifier-test-{name}", "split": "dev", "rows": rows}, indent=1))
    report(name, rows)
    print(f"\nsaved {out}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args == ["--check"]:
        for name in SETS:
            check(name)
    elif len(args) == 1 and args[0] in SETS:
        asyncio.run(main(args[0]))
    else:
        sys.exit("usage: python -m evals.verifier_test --check | numbers | written")
