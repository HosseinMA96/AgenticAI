"""Prompt-cache hits per model call, one row per saved run. Free: reads evals/results.

    uv run python -m evals.cache cache-plain cache-key      # config name prefixes
"""

import json
import sys
from pathlib import Path

RESULTS = Path(__file__).parent / "results"


def main(prefixes: list[str]) -> None:
    print("| run | calls | input cached | calls that could reuse | full hit | partial | miss | reusable tokens served | $ |")
    print("|---|---|---|---|---|---|---|---|---|")
    for prefix in prefixes:
        for f in sorted(RESULTS.glob(f"*_{prefix}*.json")):
            run = json.loads(f.read_text())
            calls = [c for r in run["rows"] for c in r.get("calls") or []]
            could = [c for c in calls if c["reusable"]]
            if not could:
                continue
            miss = sum(c["cached"] == 0 for c in could)
            full = sum(c["cached"] >= c["reusable"] for c in could)
            served = sum(min(c["cached"], c["reusable"]) for c in could) / sum(c["reusable"] for c in could)
            print(f"| {run['config']} | {len(calls)} | {sum(c['cached'] for c in calls) / sum(c['in'] for c in calls):.0%} "
                  f"| {len(could)} | {full} | {len(could) - full - miss} | {miss} | {served:.0%} "
                  f"| {sum(r['cost_usd'] for r in run['rows']):.2f} |")


if __name__ == "__main__":
    main(sys.argv[1:] or ["cache-"])
