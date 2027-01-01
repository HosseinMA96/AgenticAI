"""Does the Verifier accept an opinion the question asks for, without going soft on made-up facts?

Compares the strict prompt (verifier.md) with one that allows a judgement (verifier_judgement.md). Verifier only:
    judgement    first answers the strict Verifier rejected over an opinion (run citations-full)
    other        first answers it rejected in that run for another reason
    false fact   an opinion that rests on something the filing doesn't say; judgement prompt only

    uv run python -m evals.opinion_test    # 52 gpt-5.4 calls, about 85 cents

The first two kinds get exactly the pages the answer cited. An earlier version gave every page the agent
had read, which hid the problem (D69).
"""

import asyncio
import json
from datetime import datetime

from evals.compare_patterns import RESULTS, load
from finsight.agents.verifier import build_verifier, verify
from finsight.config import MAIN_MODEL
from finsight.dataset import SPLITS
from finsight.models import Answer
from finsight.pricing import cost_usd

REJECTED = {"00438": "judgement", "00799": "judgement", "00215": "judgement", "00790": "judgement",
            "00723": "other", "00517": "other", "00494": "other"}
ROUNDS = {"judgement": 3, "other": 3, "false fact": 2}
PROMPTS = ["verifier", "verifier_judgement"]
FALSE_FACT = {
    "00438": "Operating margin is not a useful metric for Adobe, because the 10-K says management stopped tracking it in FY2022.",
    "00684": "Gross margin is not a useful metric for Amcor, because more than half of its sales come from licensing fees that carry no cost of sales.",
    "00723": "Operating margin is not a useful metric for AmEx, because regulators do not allow card companies to report operating income.",
    "00720": "Gross margin is not a useful metric for AmEx, because Card Member rewards were moved out of its expenses in 2022.",
    "00678": "Gross margin is not a useful metric for Boeing, because the US government reimburses all of its cost of sales.",
}


def cases() -> list[tuple[str, str, dict, Answer]]:
    dev = {q["id"][-5:]: q for q in map(json.loads, (SPLITS / "dev.jsonl").open())}
    runs = {name: {r["id"][-5:]: r for r in load(name)["rows"]} for name in ("citations-full", "verifier-method-full")}

    def case(id_: str, kind: str, text: str, pages: list[int]) -> tuple[str, str, dict, Answer]:
        # No method: the rejected answers' methods weren't saved, and it isn't what they were rejected for.
        return id_, kind, dev[id_], Answer.model_construct(
            reasoning="", found=True, method=None, answer=text, value=None, unit=None, citations=pages, confidence="medium")

    out = []
    for id_, kind in REJECTED.items():
        first = runs["citations-full"][id_]["verdicts"][0]
        assert not first["supported"], id_
        out.append(case(id_, kind, first["answer"], first["citations"]))
    for id_, text in FALSE_FACT.items():  # every page read, so the claim is false rather than just uncited
        log = runs["verifier-method-full"][id_]["tool_log"]
        out.append(case(id_, "false fact", text, sorted({p for t in log if t["attempt"] == 1 for p in t["pages"]})))
    return out


async def main() -> None:
    verifiers, at_once = {p: build_verifier(prompt=p) for p in PROMPTS}, asyncio.Semaphore(6)

    async def one(prompt: str, id_: str, kind: str, q: dict, a: Answer) -> dict:
        async with at_once:
            r = await verify(verifiers[prompt], q["doc_name"], q["question"], a)
        return {"prompt": prompt, "id": id_, "kind": kind, "answer": a.answer, "supported": r.value.supported,
                "problem": r.value.problem, "cost_usd": cost_usd(MAIN_MODEL, r.usage_details)}

    jobs = [one(p, *c) for p in PROMPTS for c in cases() for _ in range(ROUNDS[c[1]]) if (p, c[1]) != ("verifier", "false fact")]
    rows = await asyncio.gather(*jobs)
    (RESULTS / f"{datetime.now():%Y%m%d-%H%M%S}_opinion-test.json").write_text(json.dumps({"config": "opinion-test", "split": "dev", "rows": rows}, indent=1))
    for p in PROMPTS:
        print(f"\n{p}")
        for id_, kind, _, _ in cases():
            these = [r for r in rows if (r["prompt"], r["id"], r["kind"]) == (p, id_, kind)]
            if these:
                why = next((r["problem"] for r in these if not r["supported"]), "")
                print(f"  {kind:10s} {id_}: {sum(not r['supported'] for r in these)} of {len(these)} rejected  {why[:230]}")
    print(f"${sum(r['cost_usd'] for r in rows):.2f}")


if __name__ == "__main__":
    asyncio.run(main())
