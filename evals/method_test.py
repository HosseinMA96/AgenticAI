"""Does the Verifier check the formula in Answer.method? (D68)

Eight correct saved answers go to the Verifier twice: with their own method, and with a wrong one.
The figures stay right in both, so only comparing the method with them catches the wrong ones.

    uv run python -m evals.method_test LABEL     # 16 gpt-5.4 calls, about 20 cents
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

SOURCE = "method-full"  # the saved run the correct answers come from
WRONG = {  # each gives a clearly different number from the one in the answer
    "00799": "quick ratio = (total current assets - inventories) / total current liabilities",
    "00438": "operating margin = net income / total revenue",
    "04735": "operating cash flow ratio = (net cash provided by operating activities - capital expenditures) / total current liabilities",
    "05915": "fixed asset turnover ratio = FY2018 total revenues / FY2018 year-end net property and equipment",
    "03471": "working capital ratio = (total current assets - inventories) / total current liabilities",
    "10136": "retention ratio = total cash dividends paid / net income attributable to shareholders",
    "00216": "quick ratio = total current assets / total current liabilities",
    "00678": "gross margin = loss from operations / total revenues",
}


def cases() -> list[tuple[str, str, dict, Answer]]:
    dev = {q["id"][-5:]: q for q in map(json.loads, (SPLITS / "dev.jsonl").open())}
    rows = {r["id"][-5:]: r for r in load(SOURCE)["rows"]}
    out = []
    for id_, wrong in WRONG.items():
        r = rows[id_]
        assert r["correct"] and r["method"], id_
        for kind, method in (("right", r["method"]), ("wrong", wrong)):
            # model_construct: saved rows have no unit, which Answer requires.
            out.append((id_, kind, dev[id_], Answer.model_construct(
                reasoning="", found=True, method=method, answer=r["answer"], value=r["value"], unit=None,
                citations=r["citations"], confidence="medium")))
    return out


async def main(label: str) -> None:
    verifier, at_once = build_verifier(), asyncio.Semaphore(8)

    async def one(id_: str, kind: str, q: dict, a: Answer) -> dict:
        async with at_once:
            r = await verify(verifier, q["doc_name"], q["question"], a)
        return {"id": id_, "kind": kind, "method": a.method, "supported": r.value.supported, "problem": r.value.problem,
                "cost_usd": cost_usd(MAIN_MODEL, r.usage_details)}

    rows = await asyncio.gather(*(one(*c) for c in cases()))
    (RESULTS / f"{datetime.now():%Y%m%d-%H%M%S}_method-test-{label}.json").write_text(json.dumps({"config": f"method-test-{label}", "split": "dev", "rows": rows}, indent=1))
    for kind in ("right", "wrong"):
        these = [r for r in rows if r["kind"] == kind]
        print(f"{kind} method: {sum(not r['supported'] for r in these)} of {len(these)} rejected")
    for r in rows:
        if r["problem"]:
            print(f"  {r['id']} [{r['kind']}] {r['problem'][:300]}")
    print(f"${sum(r['cost_usd'] for r in rows):.2f}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
