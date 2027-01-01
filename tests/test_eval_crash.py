"""One bad question, or a crash at the very end, must not throw away a whole paid eval run. Offline."""

import asyncio
import json
from contextlib import asynccontextmanager

import pytest

from evals import run as ev
from evals.judge import Verdict
from finsight.models import Answer

METRICS = {"cost_usd": 0.03, "usage": {}, "tool_calls": 1, "limit_hit": False}


def question(n: int, answer_type: str = "text") -> dict:
    return {"id": f"q{n}", "company": "X", "doc_name": "X_2022_10K", "question": "q?", "answer": "5", "answer_type": answer_type, "evidence_pages": [1]}


@pytest.fixture
def harness(monkeypatch, tmp_path):
    """Three questions, a fake agent that is always right, and a judge that fails on q2."""
    (tmp_path / "dev.jsonl").write_text("\n".join(json.dumps(question(n)) for n in (1, 2, 3)))
    monkeypatch.setattr(ev, "SPLITS", tmp_path)
    monkeypatch.setattr(ev, "EVALS", tmp_path)
    seen = []

    async def run_agent(agent, row):
        return Answer(reasoning="r", found=True, answer="5", value=None, unit=None, citations=[1], confidence="high"), METRICS

    async def judge(question, gold, candidate):
        seen.append(1)
        if len(seen) == 2:
            raise ConnectionError("judge is down")
        return Verdict(reason="ok", correct=True), {}

    monkeypatch.setattr(ev, "run_agent", run_agent)
    monkeypatch.setattr(ev, "judge_answer", judge)
    monkeypatch.setattr(ev, "build_analyst", lambda *a, **k: None)
    return tmp_path


def start(config="t"):
    return asyncio.run(ev.main("dev", None, config, "analyst", "vector", "text", False, edgar=False, concurrency=1))


def edgar(fail_on_exit: bool):
    @asynccontextmanager
    async def cm():
        yield None
        if fail_on_exit:
            raise RuntimeError("server did not stop cleanly")
    return cm


def test_a_judge_error_costs_one_score_not_the_run(harness, monkeypatch):
    monkeypatch.setattr(ev, "edgar_stdio", edgar(False))
    start()
    [f] = (harness / "results").glob("*_t.json")
    d = json.loads(f.read_text())
    bad = d["rows"][1]
    assert "judge is down" in bad["score_error"] and bad["answer"] == "5" and bad["cost_usd"] == 0.03  # the paid answer is kept
    assert d["summary"]["accuracy"] == 1.0  # 2 of the 2 that were graded: not graded is not wrong
    assert d["summary"]["score_errors"] == 1 and d["summary"]["n"] == 3
    assert not list((harness / "results").glob("*.partial.jsonl"))  # only needed after a crash


def test_finished_rows_survive_a_crash(harness, monkeypatch):
    monkeypatch.setattr(ev, "edgar_stdio", edgar(True))
    with pytest.raises(RuntimeError):
        start()
    [f] = (harness / "results").glob("*_t.partial.jsonl")
    assert [json.loads(line)["id"] for line in f.read_text().splitlines()] == ["q1", "q2", "q3"]
