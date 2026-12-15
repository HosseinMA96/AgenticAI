"""D46 layer 3 must be fail-closed (found 2026-12-14, MAF 1.20).

MAF turns an ordinary exception from *function* middleware into a tool-error result and keeps
looping, so the model would be told "error" and could try again. Only MiddlewareFailure aborts
the run. This test drives a real Agent tool loop with a stub client (offline). The model asks
for 3 pings in ONE reply (parallel calls) and the budget allows 2, so the cap is hit inside the
tool batch, where the model-call check can't see it.
"""

import asyncio

import pytest
from agent_framework import Agent, BaseChatClient, ChatResponse, Content, Message, tool
from agent_framework._middleware import ChatMiddlewareLayer
from agent_framework._tools import FunctionInvocationLayer

from finsight.middleware.budget import BudgetExceeded, RunBudget


class PingThree(FunctionInvocationLayer, ChatMiddlewareLayer, BaseChatClient):
    """Every model call asks for 3 pings at once, and remembers whether it was shown a budget error."""

    def __init__(self) -> None:
        super().__init__()
        self.calls, self.saw_budget_error = 0, False

    async def _inner_get_response(self, *, messages, stream, options, **kwargs):
        self.calls += 1
        for m in messages:
            for c in m.contents:
                if c.type == "function_result" and "tool calls of" in str(c.result) + str(getattr(c, "exception", "")):
                    self.saw_budget_error = True
        calls = [Content.from_function_call(call_id=f"c{self.calls}_{i}", name="ping", arguments={}) for i in range(3)]
        return ChatResponse(messages=[Message(role="assistant", contents=calls)], response_id=f"r{self.calls}")


pings = {"n": 0}


@tool
def ping() -> str:
    """Returns pong."""
    pings["n"] += 1
    return "pong"


def test_tool_cap_aborts_the_run_instead_of_telling_the_model():
    pings["n"] = 0
    client, budget = PingThree(), RunBudget(max_tool_calls=2)
    _, tool_check = budget.middleware()
    # Only the tool check, on purpose: it must stop the run by itself, without the model-call
    # check covering for it (D46: each layer works on its own).
    agent = Agent(client=client, name="a", tools=[ping], middleware=[tool_check])
    with pytest.raises(BudgetExceeded):
        asyncio.run(agent.run("go"))
    assert pings["n"] <= 2
    assert not client.saw_budget_error  # the model never got a chance to "handle" the stop
    assert client.calls == 1  # no second model call: the run ended inside the first tool batch
