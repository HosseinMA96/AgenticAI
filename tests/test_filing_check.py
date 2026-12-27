"""D56: tools may only open the filing the question is about. Offline, stub model."""

import asyncio
import logging

import pytest
from agent_framework import (
    Agent, BaseChatClient, ChatMiddlewareLayer, ChatResponse, Content, FunctionInvocationLayer, Message,
    MiddlewareFailure, tool,
)

from finsight.evidence import retrieved_pages
from finsight.middleware.filing import check_filing, only_filing
from finsight.orchestration import workflow as wf

RIGHT, WRONG = "ADOBE_2017_10K", "ADOBE_2016_10K"


class CallsThenAnswers(FunctionInvocationLayer, ChatMiddlewareLayer, BaseChatClient):
    """Makes the given tool calls, one per turn, then answers."""

    def __init__(self, *calls) -> None:
        super().__init__()
        self.calls = list(calls)

    async def _inner_get_response(self, *, messages, stream, options, **kwargs):
        await asyncio.sleep(0)  # let concurrent questions interleave
        if self.calls:
            name, args = self.calls.pop(0)
            content = Content.from_function_call(call_id=f"c{len(self.calls)}", name=name, arguments=args)
        else:
            content = Content.from_text("done")
        return ChatResponse(messages=[Message(role="assistant", contents=[content])])


def _agent(*calls):
    opened = []

    @tool
    def render_page(doc_name: str, page: int) -> str:
        """Opens a page."""
        opened.append(doc_name)
        return "image"

    @tool
    def calculator(expression: str) -> str:
        """No doc_name here."""
        opened.append("calculator")
        return "4"

    return Agent(client=CallsThenAnswers(*calls), tools=[render_page, calculator], middleware=[check_filing]), opened


def _page(doc_name):
    return ("render_page", {"doc_name": doc_name, "page": 57})


def _run(agent, doc_name=RIGHT):
    async def go():
        with only_filing(doc_name):
            return await agent.run("go")
    return asyncio.run(go())


def test_wrong_filing_is_refused_and_the_model_can_retry(caplog):
    caplog.set_level(logging.INFO, logger="finsight.calls")
    agent, opened = _agent(_page(WRONG), _page(RIGHT))
    response = _run(agent)
    assert opened == [RIGHT]  # the wrong filing was never touched
    results = [str(c.result) for m in response.messages for c in m.contents if c.type == "function_result"]
    assert RIGHT in results[0]  # the refusal names the right one
    lines = [r.getMessage() for r in caplog.records if r.name == "finsight.calls"]
    assert len(lines) == 1 and "REFUSED" in lines[0] and WRONG not in lines[0]


def test_a_refused_page_does_not_count_as_read():
    """Otherwise the model could cite a page it was never shown (D30)."""
    refused, _ = _agent(_page(WRONG))
    opened, _ = _agent(_page(RIGHT))
    assert retrieved_pages(_run(refused)) == set()
    assert retrieved_pages(_run(opened)) == {57}


def test_tools_without_a_filing_pass_through():
    agent, opened = _agent(("calculator", {"expression": "2+2"}))
    asyncio.run(agent.run("go"))  # even outside only_filing, as in the Verifier
    assert opened == ["calculator"]


def test_forgetting_only_filing_stops_the_run():
    agent, opened = _agent(_page(RIGHT))
    with pytest.raises(MiddlewareFailure):
        asyncio.run(agent.run("go"))
    assert opened == []


def test_two_questions_at_once_keep_their_own_filing():
    (a, opened_a), (b, opened_b) = _agent(_page(RIGHT)), _agent(_page(WRONG))

    async def one(agent, doc_name):
        with only_filing(doc_name):
            await agent.run("go")

    async def both():
        await asyncio.gather(one(a, RIGHT), one(b, WRONG))
    asyncio.run(both())
    assert (opened_a, opened_b) == ([RIGHT], [WRONG])


@pytest.mark.parametrize("mode", ["handoff", "makerchecker", "concurrent"])
def test_every_pattern_runs_inside_the_check(mode, monkeypatch):
    """The nested patterns start their own workflows, so prove the filing reaches an agent inside one."""
    from agent_framework import WorkflowBuilder, WorkflowContext, executor
    from finsight.models import Answer, Route
    from finsight.orchestration.messages import Question, Routed
    agent, opened = _agent(_page(WRONG), _page(RIGHT))

    @executor(id="inner")
    async def inner(text: str, ctx: WorkflowContext) -> None:
        await agent.run(text)

    async def ask_nested(workflow, doc_name, prompt):
        await workflow.run("go")
        from types import SimpleNamespace
        return (Answer(reasoning="r", found=True, answer="1", value=1, unit="x", citations=[57], confidence="high"),
                SimpleNamespace(messages=[], usage_details={}), "inner")

    name = {"handoff": "handoff", "makerchecker": "maker_checker", "concurrent": "concurrent"}[mode]
    monkeypatch.setattr(wf, f"build_{name}", lambda *a, **k: WorkflowBuilder(start_executor=inner).build())
    monkeypatch.setattr(wf, f"ask_{name}", ask_nested)
    node = wf.ResearchNode(mode=mode)
    routed = Routed(question=Question(doc_name=RIGHT, question="q"), route=Route(label="lookup", reason="r"), steps=[])
    asyncio.run(WorkflowBuilder(start_executor=node).build().run(routed))
    assert opened == [RIGHT]
