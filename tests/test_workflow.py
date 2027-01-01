"""Offline wiring tests for the workflow graph (D34). Stub agents, no model calls.

They prove the edges, not the agents: oos skips research, a failed check retries once,
a second failure pauses for a human, and the pause is saved in a checkpoint.
"""

import asyncio
from types import SimpleNamespace

import pytest

from agent_framework import Content, Message
from agent_framework.exceptions import ChatClientException
from pydantic import ValidationError

from finsight.models import Answer, Route, Verdict
from finsight.orchestration import workflow as wf
from finsight.orchestration.messages import Question, ReviewDecision, ReviewRequest


def answer(confidence="medium") -> Answer:
    return Answer(reasoning="r", found=True, answer="0.83", value=0.83, unit="ratio", citations=[57], confidence=confidence)


def fake(value) -> SimpleNamespace:
    """Just enough of an AgentResponse: the typed value, no messages, no usage."""
    return SimpleNamespace(value=value, messages=[], usage_details={})


@pytest.fixture
def stubs(monkeypatch):
    """Replace the three agents. Returns a dict to set the route label and the verdicts, and to count calls."""
    s = {"label": "analysis", "supported": [True], "asks": [], "verifies": 0}
    for name in ("build_router", "build_analyst", "build_verifier"):
        monkeypatch.setattr(wf, name, lambda *a, **k: None)

    async def route(agent, doc, q):
        return fake(Route(label=s["label"], reason="stub"))

    async def ask(agent, doc, prompt, reasoning=None):
        s["asks"].append((prompt, reasoning))
        if s.get("broken_retry") and len(s["asks"]) == 2:
            # What the real client raises when the reply breaks Answer's validator.
            try:
                Answer(reasoning="r", found=False, answer="none", value=1.0, unit="x", citations=[1], confidence="low")
            except ValidationError as v:
                raise ChatClientException("failed to complete the prompt") from v
        return fake(answer(s.get("confidence", "medium")))

    async def verify(agent, doc, q, a):
        ok = s["supported"][min(s["verifies"], len(s["supported"]) - 1)]
        s["verifies"] += 1
        return fake(Verdict(check="c", supported=ok, problem=None if ok else "wrong year"))

    monkeypatch.setattr(wf, "route", route)
    monkeypatch.setattr(wf, "ask", ask)
    monkeypatch.setattr(wf, "verify", verify)
    return s


def run(workflow, **kw):
    return asyncio.run(workflow.run(**kw))


Q = Question(doc_name="ADOBE_2017_10K", question="ratio?")


def test_oos_skips_research(stubs):
    stubs["label"] = "oos"
    report = run(wf.build_workflow(), message=Q).get_outputs()[-1]
    assert report.status == "oos" and stubs["asks"] == []


def test_verified_first_try_and_analysis_gets_reasoning(stubs):
    report = run(wf.build_workflow(), message=Q).get_outputs()[-1]
    assert (report.status, report.attempts) == ("verified", 1)
    assert stubs["asks"][0][1] == wf.ANALYSIS_REASONING


def test_lookup_gets_no_reasoning(stubs):
    stubs["label"] = "lookup"
    run(wf.build_workflow(), message=Q)
    assert stubs["asks"][0][1] is None


def test_one_failure_retries_with_the_problem(stubs):
    stubs["supported"] = [False, True]
    report = run(wf.build_workflow(), message=Q).get_outputs()[-1]
    assert (report.status, report.attempts) == ("verified", 2)
    assert [st.agent for st in report.steps] == ["router", "research", "verifier", "research", "verifier"]
    assert "wrong year" in stubs["asks"][1][0]  # the retry prompt carries the Verifier's problem
    # The rejection is still there after the retry passed.
    assert [(st.checked_answer, st.checked_citations, st.verdict.problem) for st in report.steps if st.verdict] == [
        ("0.83", [57], "wrong year"), ("0.83", [57], None)]


def test_two_failures_pause_for_a_human_then_resume(stubs, tmp_path):
    stubs["supported"] = [False]
    storage = wf.FileCheckpointStorage(tmp_path, allowed_checkpoint_types=wf.CHECKPOINT_TYPES)
    workflow = wf.build_workflow(checkpoint_storage=storage)
    result = run(workflow, message=Q)
    assert result.get_outputs() == [] and len(stubs["asks"]) == 2  # paused after one retry, no third try
    req = result.get_request_info_events()[0]

    # The pause is in the checkpoint as a real ReviewRequest, not a dict: the allow-list covers it.
    saved = asyncio.run(storage.get_latest(workflow_name="finsight"))
    pending = list(saved.pending_request_info_events.values())[0]
    assert isinstance(pending.data, ReviewRequest)

    result = run(workflow, responses={req.request_id: ReviewDecision(approved=False, note="bad page")})
    report = result.get_outputs()[-1]
    assert (report.status, report.reviewer_note) == ("human_rejected", "bad page")


def test_low_confidence_goes_to_a_human_even_when_verified(stubs):
    stubs["confidence"] = "low"
    result = run(wf.build_workflow(), message=Q)
    assert result.get_outputs() == [] and len(stubs["asks"]) == 1  # no retry: the Verifier passed it
    assert result.get_request_info_events()[0].data.reason == "low_confidence"


def test_a_new_workflow_object_resumes_from_the_checkpoint(stubs, tmp_path):
    # A restart: the workflow that paused is gone; a freshly built one answers from the checkpoint alone.
    stubs["supported"] = [False]
    storage = wf.FileCheckpointStorage(tmp_path, allowed_checkpoint_types=wf.CHECKPOINT_TYPES)
    run(wf.build_workflow(checkpoint_storage=storage), message=Q)
    saved = asyncio.run(storage.get_latest(workflow_name="finsight"))
    (request_id, _), = saved.pending_request_info_events.items()
    result = run(wf.build_workflow(checkpoint_storage=storage), checkpoint_id=saved.checkpoint_id,
                 responses={request_id: ReviewDecision(approved=True)})
    assert result.get_outputs()[-1].status == "human_approved"


def test_a_broken_retry_keeps_the_first_answer(stubs):
    stubs["supported"], stubs["broken_retry"] = [False, True], True
    report = run(wf.build_workflow(), message=Q).get_outputs()[-1]
    assert (report.status, report.attempts, report.answer.value) == ("verified", 2, 0.83)


def calculating(monkeypatch, methods):
    """Each ask uses the calculator and gives the next method in the list."""
    left, prompts = iter(methods), []

    async def ask(agent, doc, prompt, reasoning=None):
        prompts.append(prompt)
        r = fake(answer().model_copy(update={"method": next(left)}))
        r.messages = [Message("assistant", [Content.from_function_call(call_id="1", name="calculator", arguments="{}")])]
        return r

    monkeypatch.setattr(wf, "ask", ask)
    return prompts


@pytest.mark.parametrize("empty", [None, "  "])
def test_calculated_without_a_method_is_sent_back_without_a_verifier_call(stubs, monkeypatch, empty):
    prompts = calculating(monkeypatch, [empty, "ratio = a / b"])
    report = run(wf.build_workflow(), message=Q).get_outputs()[-1]
    assert (report.status, report.attempts, report.answer.method) == ("verified", 2, "ratio = a / b")
    assert stubs["verifies"] == 1  # only the second answer reached the model
    assert "`method`" in prompts[1]
    assert [st.detail for st in report.steps if st.verdict] == ["code check", ""]  # rejections by code are kept too


def test_still_no_method_on_the_retry_is_left_to_the_verifier(stubs, monkeypatch):
    # The calculator may only have been a cross-check (00720), so a missing method alone never calls a human.
    calculating(monkeypatch, [None, None])
    report = run(wf.build_workflow(), message=Q).get_outputs()[-1]
    assert (report.status, report.attempts) == ("verified", 2) and stubs["verifies"] == 1


def test_no_method_after_another_rejection_is_left_to_the_verifier(stubs, monkeypatch):
    # What happened to 00720: the Verifier rejected attempt 1, then the code check rejected attempt 2.
    stubs["supported"] = [False, True]
    calculating(monkeypatch, ["ratio = a / b", None])
    assert run(wf.build_workflow(), message=Q).get_outputs()[-1].status == "verified"


def test_calculated_with_a_method_passes_first_time(stubs, monkeypatch):
    calculating(monkeypatch, ["ratio = a / b"])
    assert run(wf.build_workflow(), message=Q).get_outputs()[-1].attempts == 1


def escalating(monkeypatch, first_is_broken=False):
    """nano first, gpt-5.4 on the retry. Returns (workflow, the model of each ask)."""
    used = []
    monkeypatch.setattr(wf, "build_analyst", lambda *a, model, **k: model)  # the "agent" is just its model name

    async def ask(agent, doc, prompt, reasoning=None):
        used.append(agent)
        if first_is_broken and len(used) == 1:
            try:
                Answer(reasoning="r", found=False, answer="none", value=1.0, unit="x", citations=[1], confidence="low")
            except ValidationError as v:
                raise ChatClientException("failed to complete the prompt") from v
        return fake(answer())

    monkeypatch.setattr(wf, "ask", ask)
    return wf.build_workflow(research_model=wf.CHEAP_MODEL, retry_model=wf.MAIN_MODEL), used


def test_a_rejected_cheap_answer_goes_to_the_main_model(stubs, monkeypatch):
    stubs["supported"] = [False, True]
    workflow, used = escalating(monkeypatch)
    report = run(workflow, message=Q).get_outputs()[-1]
    assert used == [wf.CHEAP_MODEL, wf.MAIN_MODEL]
    # Each step is priced with the model that really ran.
    assert [st.model for st in report.steps if st.agent == "research"] == used


def test_an_accepted_cheap_answer_never_reaches_the_main_model(stubs, monkeypatch):
    workflow, used = escalating(monkeypatch)
    assert run(workflow, message=Q).get_outputs()[-1].status == "verified"
    assert used == [wf.CHEAP_MODEL]


def test_an_invalid_cheap_answer_goes_straight_to_the_main_model(stubs, monkeypatch):
    workflow, used = escalating(monkeypatch, first_is_broken=True)
    report = run(workflow, message=Q).get_outputs()[-1]
    assert used == [wf.CHEAP_MODEL, wf.MAIN_MODEL]
    assert (report.status, report.attempts) == ("verified", 1)


def test_handoff_without_a_valid_answer_becomes_not_found():
    # Lesson w3_step2 --break: the run can end on plain text ("I'm handing this off...") with no tool call.
    # That must not pass as an answer.
    from agent_framework import AgentResponse, Message

    from finsight.orchestration.handoff import ask_handoff

    class FakeHandoff:
        async def run(self, prompt):
            reply = AgentResponse(messages=[Message("assistant", ["I'm handing this off to the deep analyst."], author_name="quick")])
            return SimpleNamespace(get_outputs=lambda: [reply])

    answer, _, who = asyncio.run(ask_handoff(FakeHandoff(), "X_2022_10K", "ratio?"))
    assert (answer.found, answer.citations, who) == (False, [], "quick")


def test_one_budget_reaches_every_agent(stubs, monkeypatch):
    """D46 layer 3: Router, Research and Verifier must count into the same RunBudget.
    A builder that drops it would spend money the budget never sees (lesson w3_step6)."""
    seen = {}
    for name in ("build_router", "build_analyst", "build_verifier"):
        monkeypatch.setattr(wf, name, lambda *a, _n=name, **k: seen.__setitem__(_n, k.get("middleware")))
    wf.build_workflow(budget=wf.RunBudget(max_usd=0.5))
    lists = list(seen.values())
    assert len(lists) == 3 and lists[0] is not None
    assert all(m is lists[0] for m in lists)  # the same list object, not three copies
    assert {"count_model_calls", "count_tool_calls"} <= {m.__name__ for m in lists[0]}  # the log is always there, so check the budget is too


def test_cli_run_is_cut_off_by_the_hard_timeout(stubs, monkeypatch):
    """D46: every run gets layer 4, the CLI too, not just evals.run."""
    import contextlib

    @contextlib.asynccontextmanager
    async def no_edgar():
        yield None

    async def hang(*a, **k):
        await asyncio.Event().wait()  # a call that never returns
    monkeypatch.setattr(wf, "edgar_stdio", no_edgar)
    monkeypatch.setattr(wf, "ask", hang)
    monkeypatch.setattr(wf, "RUN_HARD_TIMEOUT_S", 0.05)
    with pytest.raises(SystemExit, match="timeout"):
        asyncio.run(asyncio.wait_for(wf._main("ADOBE_2017_10K", "ratio?"), 5))  # outer 5 s only guards the test
