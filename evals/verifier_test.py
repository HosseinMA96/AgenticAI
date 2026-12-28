"""Can the Verifier catch mistakes, and can a cheaper model do it? (Week 4)

Saved dev runs can't tell us: a mistake it caught and got fixed counts as correct there. So we plant
mistakes. 20 correct saved answers, each with one broken twin, go to the Verifier alone.

    uv run python -m evals.verifier_test --check    # offline: are the planted mistakes really wrong?
    uv run python -m evals.verifier_test            # about 60 cents: gpt-5.4 once, nano three times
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
    kind: str  # "wrong year": a real figure from the same page; "wrong number"; "wrong page": right answer, page without it
    answer: str | None = None
    value: float | None = None
    citations: list[int] | None = None


BROKEN = {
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
# Words the right page has and the wrong page must not have, checked by --check.
MUST_BE_ABSENT = {
    "financebench_id_04735": ["total current liabilities", "provided by operating activities"],
    "financebench_id_00566": ["long-term debt", "debt maturing"],
    "financebench_id_01244": ["dividend"],
    "financebench_id_01981": ["retention", "retain"],
    "financebench_id_00859": ["cross currency", "32,502", "32.5"],
    "financebench_id_00799": ["total current", "receivable"],
}


def cases() -> list[tuple[str, str, str, Answer]]:
    """(kind, doc_name, question, answer): every correct answer, and its broken twin."""
    dev = {q["id"]: q for q in map(json.loads, DEV.open())}
    saved = [r for s in SOURCES for r in load(s)["rows"]]
    out = []
    for id_, b in BROKEN.items():
        row = next(r for r in saved if r["id"] == id_ and r["correct"] and r["citation_hit"])
        # model_construct skips validation: saved rows have no unit, which Answer requires. The answer text states it.
        good = Answer.model_construct(reasoning="", found=True, answer=row["answer"], value=row["value"], unit=None,
                                      citations=row["citations"], confidence="medium")
        bad = good.model_copy(update={k: v for k, v in b._asdict().items() if k != "kind" and v is not None})
        q = dev[id_]
        out += [("correct", q["doc_name"], q["question"], good), (b.kind, q["doc_name"], q["question"], bad)]
    return out


def check() -> None:
    for (id_, b), (_, doc, _, good) in zip(BROKEN.items(), cases()[::2], strict=True):
        if b.kind == "wrong page":
            text = load_pages(doc)[b.citations[0] - 1].lower()
            found = [w for w in MUST_BE_ABSENT[id_] if w in text]
            assert text.strip() and not found, f"{id_}: page {b.citations} contains {found}"
        else:  # far enough apart that it can't be called rounding
            assert abs(good.value - b.value) > 0.001 * abs(good.value), id_
    print(f"ok: {len(BROKEN)} planted mistakes, {len(cases())} cases")


async def run(model: str) -> list[dict]:
    verifier, at_once = build_verifier(model=model), asyncio.Semaphore(8)

    async def one(round_: int, kind: str, doc: str, question: str, answer: Answer) -> dict:
        async with at_once:
            started = time.monotonic()
            response = await verify(verifier, doc, question, answer)
        return {"model": model, "round": round_, "kind": kind, "doc_name": doc, "answer": answer.answer,
                "citations": answer.citations, "supported": response.value.supported, "problem": response.value.problem,
                "seconds": time.monotonic() - started, "cost_usd": cost_usd(model, response.usage_details)}

    return await asyncio.gather(*(one(n, *c) for n in range(1, ROUNDS[model] + 1) for c in cases()))


def report(rows: list[dict]) -> None:
    print(f"\n{'model':<14}{'round':>5}  {'correct rejected':>16}  {'wrong year':>10}  {'wrong number':>12}  {'wrong page':>10}   (mistakes let through)")
    for model in ROUNDS:
        for n in range(1, ROUNDS[model] + 1):
            mine = [r for r in rows if r["model"] == model and r["round"] == n]
            of = lambda kind, supported: f"{sum(r['supported'] == supported for r in mine if r['kind'] == kind)} of {sum(r['kind'] == kind for r in mine)}"
            print(f"{model:<14}{n:>5}  {of('correct', False):>16}  {of('wrong year', True):>10}  {of('wrong number', True):>12}  {of('wrong page', True):>10}")
        mine = [r for r in rows if r["model"] == model]
        print(f"{'':<14}{sum(r['cost_usd'] for r in mine) / len(mine) * 100:.2f}¢ and {median(r['seconds'] for r in mine):.1f} s per check; "
              f"total ${sum(r['cost_usd'] for r in mine):.2f}")
    print("\nMistakes made by either model:")
    for r in rows:
        if r["supported"] != (r["kind"] == "correct"):
            print(f"  {r['model']} r{r['round']} [{r['kind']}] {r['doc_name']} p{r['citations']}: {r['answer'][:90]}\n      -> {r['problem'] or 'said supported'}"[:420])


async def main() -> None:
    check()
    rows = [r for rs in await asyncio.gather(*(run(m) for m in ROUNDS)) for r in rs]
    out = RESULTS / f"{datetime.now():%Y%m%d-%H%M%S}_verifier-test.json"
    out.write_text(json.dumps({"config": "verifier-test", "split": "dev", "rows": rows}, indent=1))
    report(rows)
    print(f"\nsaved {out}")


if __name__ == "__main__":
    check() if "--check" in sys.argv else asyncio.run(main())
