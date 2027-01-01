"""Does the Verifier accept an opinion the question asks for, without going soft on made-up facts?

Five dev questions ask whether a metric is useful for the company. Two kinds of answer, Verifier only:
    opinion      the first answers it rejected in the run verifier-method-full, though their figures were right
    false fact   the same questions, with an opinion that rests on something the filing doesn't say

    uv run python -m evals.opinion_test LABEL [opinion]    # 10 gpt-5.4 calls, or only the 5 opinions

The rejected answers' own citations weren't saved, so each case gets every page the agent had read by then.
"""

import asyncio
import json
import sys
from datetime import datetime

from evals.compare_patterns import RESULTS, load
from finsight.agents.verifier import build_verifier, verify
from finsight.config import MAIN_MODEL
from finsight.dataset import SPLITS
from finsight.models import Answer
from finsight.pricing import cost_usd

SOURCE = "verifier-method-full"
FALSE_FACT = {
    "00438": "Operating margin is not a useful metric for Adobe, because the 10-K says management stopped tracking it in FY2022.",
    "00684": "Gross margin is not a useful metric for Amcor, because more than half of its sales come from licensing fees that carry no cost of sales.",
    "00723": "Operating margin is not a useful metric for AmEx, because regulators do not allow card companies to report operating income.",
    "00720": "Gross margin is not a useful metric for AmEx, because Card Member rewards were moved out of its expenses in 2022.",
    "00678": "Gross margin is not a useful metric for Boeing, because the US government reimburses all of its cost of sales.",
}


def cases() -> list[tuple[str, str, dict, Answer]]:
    dev = {q["id"][-5:]: q for q in map(json.loads, (SPLITS / "dev.jsonl").open())}
    rows = {r["id"][-5:]: r for r in load(SOURCE)["rows"]}
    out = []
    for id_, false in FALSE_FACT.items():
        first = rows[id_]["verdicts"][0]
        pages = {p for t in rows[id_]["tool_log"] if t["attempt"] == 1 for p in t["pages"]}
        assert not first["supported"], id_
        for kind, text in (("opinion", first["answer"]), ("false fact", false)):
            out.append((id_, kind, dev[id_], Answer.model_construct(
                reasoning="", found=True, method=None, answer=text, value=None, unit=None,
                citations=sorted(pages), confidence="medium")))
    return out


async def main(label: str, only: str | None = None) -> None:
    verifier, at_once = build_verifier(), asyncio.Semaphore(5)

    async def one(id_: str, kind: str, q: dict, a: Answer) -> dict:
        async with at_once:
            r = await verify(verifier, q["doc_name"], q["question"], a)
        return {"id": id_, "kind": kind, "answer": a.answer, "supported": r.value.supported, "problem": r.value.problem,
                "cost_usd": cost_usd(MAIN_MODEL, r.usage_details)}

    rows = await asyncio.gather(*(one(*c) for c in cases() if only in (None, c[1])))
    (RESULTS / f"{datetime.now():%Y%m%d-%H%M%S}_opinion-test-{label}.json").write_text(json.dumps({"config": f"opinion-test-{label}", "split": "dev", "rows": rows}, indent=1))
    for kind in ("opinion", "false fact"):
        these = [r for r in rows if r["kind"] == kind]
        if these:
            print(f"{kind}: {sum(not r['supported'] for r in these)} of {len(these)} rejected")
    for r in rows:
        print(f"  {r['id']} [{r['kind']}] {'ok' if r['supported'] else r['problem'][:260]}")
    print(f"${sum(r['cost_usd'] for r in rows):.2f}")


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
