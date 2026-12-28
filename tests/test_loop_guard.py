"""D59: an agent can't keep paying for what it already has. Offline, stub model."""

import asyncio
import logging

import pytest
from agent_framework import (
    Agent, BaseChatClient, ChatMiddlewareLayer, ChatResponse, Content, FunctionInvocationLayer, Message, tool,
)

from finsight.config import MAX_REPEATS
from finsight.evidence import retrieved_pages
from finsight.middleware.budget import RunBudget
from finsight.middleware.loop import LOOP_GUARD, SAME_CALL, SAME_RESULT
from finsight.orchestration import workflow as wf


class Scripted(FunctionInvocationLayer, ChatMiddlewareLayer, BaseChatClient):
    """Makes the given calls, one list per turn. Answers when the list is empty or its tools are gone."""

    def __init__(self, *turns) -> None:
        super().__init__()
        self.turns, self.asked = list(turns), 0

    async def _inner_get_response(self, *, messages, stream, options, **kwargs):
        self.asked += 1
        await asyncio.sleep(0)  # let concurrent runs interleave
        if not self.turns or options.get("tool_choice") == "none":
            return ChatResponse(messages=[Message(role="assistant", contents=[Content.from_text("answer")])])
        return ChatResponse(messages=[Message(role="assistant", contents=[
            Content.from_function_call(call_id=f"t{self.asked}c{i}", name=name, arguments=args)
            for i, (name, args) in enumerate(self.turns.pop(0))])])


def make(*turns, middleware=LOOP_GUARD):
    ran = []

    @tool
    def search(query: str) -> str:
        """Every query with the same first word finds the same page."""
        ran.append(query)
        return f"[page {len(query.split()[0])}]\n" + query.split()[0] * 1000

    @tool
    def calculator(expression: str) -> str:
        """Always 4."""
        ran.append(expression)
        return "4"

    @tool
    def render_page(page: int) -> Content:
        """Every page looks the same."""
        ran.append(page)
        return Content.from_data(b"x" * 2000, "image/png")

    @tool
    def flaky(query: str) -> str:
        """Crashes the first time."""
        ran.append(query)
        if len(ran) == 1:
            raise ConnectionError("network")
        return "fine"

    model = Scripted(*turns)
    return Agent(client=model, name="t", tools=[search, calculator, render_page, flaky], middleware=middleware), model, ran


def results(response) -> list[str]:
    return [str(c.result) for m in response.messages for c in m.contents if c.type == "function_result"]


def s(query):
    return ("search", {"query": query})


def test_same_call_runs_once():
    agent, _, ran = make([s("cash flow")], [s("cash flow")])
    out = results(asyncio.run(agent.run("go")))
    assert ran == ["cash flow"] and out[1] == SAME_CALL


def test_reworded_search_with_the_same_pages_sends_them_once():
    agent, _, ran = make([s("cash flow")], [s("cash flow 2017")])
    out = results(asyncio.run(agent.run("go")))
    assert len(ran) == 2 and "[page 4]" in out[0] and out[1] == SAME_RESULT


def test_new_pages_and_small_equal_results_pass():
    agent, _, ran = make([s("cash flow")], [s("balance sheet")],
                         [("calculator", {"expression": "2+2"})], [("calculator", {"expression": "8/2"})])
    out = results(asyncio.run(agent.run("go")))
    assert len(ran) == 4 and not any(r.startswith("error") for r in out)


def test_a_crashed_call_may_be_tried_again():
    agent, _, ran = make([("flaky", {"query": "q"})], [("flaky", {"query": "q"})])
    assert results(asyncio.run(agent.run("go")))[1] == "fine" and len(ran) == 2


def test_a_stuck_model_loses_its_tools_and_answers(caplog):
    caplog.set_level(logging.INFO, logger="finsight.calls")
    agent, model, ran = make(*[[s("cash flow")]] * 9)
    response = asyncio.run(agent.run("go"))
    assert response.text.endswith("answer") and len(ran) == 1
    assert model.asked == 1 + MAX_REPEATS + 1  # the real call, the repeats, the forced answer
    lines = [r.getMessage() for r in caplog.records]
    assert sum("REPEAT" in x for x in lines) == MAX_REPEATS and "NO TOOLS" in lines[-1]
    assert not any("cash" in x for x in lines)  # metadata only (D53)


def test_twins_in_one_turn_count_as_one_repeat():
    agent, model, ran = make([s("cash flow")] * (MAX_REPEATS + 2), [s("balance sheet")])
    asyncio.run(agent.run("go"))
    assert ran == ["cash flow", "balance sheet"]  # it kept its tools


def test_a_repeated_image_is_sent_once_and_the_first_still_counts_as_read():
    agent, _, _ = make([("render_page", {"page": 57})], [("render_page", {"page": 57})])
    response = asyncio.run(agent.run("go"))
    assert results(response)[1] == SAME_CALL and retrieved_pages(response) == {57}


def test_each_run_has_its_own_memory():
    """Same agent again (the unread-citation retry), and two agents at once (Analyst and Verifier)."""
    (a, _, ran_a), (b, _, ran_b) = make([s("cash flow")], [], [s("cash flow")]), make([s("cash flow")])

    async def go():
        await asyncio.gather(a.run("go"), b.run("go"))
        await a.run("go")
    asyncio.run(go())
    assert (len(ran_a), len(ran_b)) == (2, 1)


def test_refused_calls_still_count_against_the_budget():
    budget = RunBudget(max_tool_calls=10)
    agent, _, _ = make([s("cash flow")], [s("cash flow")], middleware=[*budget.middleware(), *LOOP_GUARD])
    asyncio.run(agent.run("go"))
    assert budget.tool_calls == 2


@pytest.mark.parametrize("mode", ["router", "handoff", "makerchecker", "concurrent"])
def test_the_workflow_gives_the_guard_to_its_agents(mode, monkeypatch):
    seen = []
    for name in ("build_router", "build_analyst", "build_verifier"):
        monkeypatch.setattr(wf, name, lambda *a, middleware=None, **k: seen.append(middleware))
    workflow = wf.build_workflow(research=mode)
    node = next(e for e in workflow.get_executors_list() if e.id == "research")
    assert all(g in mw for mw in [*seen, node.middleware] for g in LOOP_GUARD)
