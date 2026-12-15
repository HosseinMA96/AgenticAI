"""D46 layers 3-4 in the eval harness: every question ends, and the row says why. Offline, fake workflows."""

import asyncio
from types import SimpleNamespace

from evals import run as ev

ROW = {"doc_name": "ADOBE_2017_10K", "question": "q?"}


def fake_build(behaviour):
    def build(*tools, research="router", budget=None):
        async def run(q):
            await behaviour(budget)
        return SimpleNamespace(run=run)
    return build


def test_budget_stop_is_recorded(monkeypatch):
    async def overspend(budget):
        budget.spent_usd = 0.6  # as if the model calls so far had cost this much
        budget.check()  # what the middleware does before the next call
    monkeypatch.setattr(ev, "build_workflow", fake_build(overspend))
    answer, m = asyncio.run(ev.run_workflow([], ROW))
    assert answer is None
    assert m["exit_reason"] == "budget" and m["cost_usd"] == 0.6 and "$0.600 of $0.500" in m["stop_detail"]


def test_a_hanging_run_is_cut_off_by_the_hard_timeout(monkeypatch):
    async def hang(budget):
        await asyncio.Event().wait()  # a call that never returns: no budget check ever runs
    monkeypatch.setattr(ev, "build_workflow", fake_build(hang))
    monkeypatch.setattr(ev, "RUN_HARD_TIMEOUT_S", 0.05)
    answer, m = asyncio.run(asyncio.wait_for(ev.run_workflow([], ROW), 5))  # the outer 5 s only guards the test
    assert answer is None and m["exit_reason"] == "timeout"


def test_each_429_retry_gets_a_fresh_budget(monkeypatch):
    """D49: quota waits never count against the agent."""
    seen = []

    async def rate_limited_once(budget):
        seen.append(budget)
        if len(seen) == 1:
            raise ev.openai.RateLimitError("429", response=SimpleNamespace(request=None, status_code=429, headers={}), body=None)
        budget.spent_usd = 0.6
        budget.check()
    monkeypatch.setattr(ev, "build_workflow", fake_build(rate_limited_once))
    real_sleep = asyncio.sleep
    monkeypatch.setattr(ev.asyncio, "sleep", lambda s: real_sleep(0))  # skip the backoff wait
    _, m = asyncio.run(ev.run_workflow([], ROW))
    assert len(seen) == 2 and seen[0] is not seen[1]
    assert m["exit_reason"] == "budget"
