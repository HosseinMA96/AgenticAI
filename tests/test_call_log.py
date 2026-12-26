"""D53: one metadata line per call, stops included, and no text ever."""

import asyncio
import logging

import pytest
from agent_framework import (
    Agent, BaseChatClient, ChatMiddlewareLayer, ChatResponse, Content, FunctionInvocationLayer, Message, tool,
)

from finsight.middleware.budget import BudgetExceeded, RunBudget
from finsight.middleware.log import CALL_LOG


class OneToolThenAnswer(FunctionInvocationLayer, ChatMiddlewareLayer, BaseChatClient):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    async def _inner_get_response(self, *, messages, stream, options, **kwargs):
        self.calls += 1
        await asyncio.sleep(0)  # let concurrent agents interleave
        content = (Content.from_function_call(call_id="c1", name="lookup", arguments={"q": "SECRET-ARG"})
                   if self.calls == 1 else Content.from_text("SECRET-ANSWER"))
        return ChatResponse(messages=[Message(role="assistant", contents=[content])], response_id=f"r{self.calls}",
                            usage_details={"input_token_count": 10, "output_token_count": 2})


@tool
def lookup(q: str) -> str:
    """Looks something up."""
    return "SECRET-RESULT"


@tool(name="lookup")
def broken_lookup(q: str) -> str:
    """Fails."""
    raise ValueError("SECRET-ERROR")


def _agent(name="analyst", fn=lookup, extra=()):
    return Agent(client=OneToolThenAnswer(), name=name, tools=[fn], middleware=[*CALL_LOG, *extra])


@pytest.fixture
def lines(caplog):
    caplog.set_level(logging.INFO, logger="finsight.calls")
    return lambda: [r.getMessage() for r in caplog.records if r.name == "finsight.calls"]


def test_one_line_per_call_without_text(lines):
    asyncio.run(_agent().run("SECRET-PROMPT"))
    assert [line.split()[:2] for line in lines()] == [
        ["analyst", "model"], ["analyst", "tool"], ["analyst", "model"], ["analyst", "agent"]]
    assert "in=10 cached=0 out=2" in lines()[0]
    assert "SECRET" not in "".join(lines())


def test_a_failing_tool_logs_the_error_type_not_its_message(lines):
    asyncio.run(_agent(fn=broken_lookup).run("go"))
    assert "ValueError" in lines()[1]
    assert "SECRET" not in "".join(lines())


def test_a_budget_stop_is_logged_and_still_stops(lines):
    budget = RunBudget(max_tool_calls=0)
    _, tool_check = budget.middleware()
    with pytest.raises(BudgetExceeded):
        asyncio.run(_agent(extra=[tool_check]).run("go"))
    assert any(line.split()[1] == "tool" and "BudgetExceeded" in line for line in lines())


def test_concurrent_agents_keep_their_own_names(lines):
    async def both():
        await asyncio.gather(_agent("a").run("go"), _agent("b").run("go"))
    asyncio.run(both())
    assert sorted(line.split()[0] for line in lines()) == ["a"] * 4 + ["b"] * 4
