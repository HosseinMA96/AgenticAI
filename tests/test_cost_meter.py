"""D54: the budget also says who spent the money, and the parts add up to its total."""

import asyncio

import pytest
from agent_framework import (
    Agent, BaseChatClient, ChatMiddlewareLayer, ChatResponse, Content, FunctionInvocationLayer, Message,
)

from finsight.middleware.budget import RunBudget
from finsight.middleware.log import CALL_LOG

USAGE = {"input_token_count": 1000, "cache_read_input_token_count": 600, "output_token_count": 100}


class Answer(FunctionInvocationLayer, ChatMiddlewareLayer, BaseChatClient):
    def __init__(self, model: str) -> None:
        super().__init__()
        self.model = model

    async def _inner_get_response(self, *, messages, stream, options, **kwargs):
        await asyncio.sleep(0)  # let concurrent agents interleave
        return ChatResponse(messages=[Message(role="assistant", contents=[Content.from_text("ok")])],
                            usage_details=USAGE)


def _agent(name: str, model: str, budget: RunBudget) -> Agent:
    return Agent(client=Answer(model), name=name, middleware=[*CALL_LOG, *budget.middleware()])


def test_each_agent_is_billed_at_its_own_model_and_cached_rate():
    budget = RunBudget()

    async def both():
        await asyncio.gather(_agent("router", "gpt-5.4-nano", budget).run("go"),
                             _agent("analyst", "gpt-5.4", budget).run("go"))
    asyncio.run(both())

    nano, main = budget.by_agent["router", "gpt-5.4-nano"], budget.by_agent["analyst", "gpt-5.4"]
    assert nano.usd == pytest.approx((400 * 0.20 + 600 * 0.02 + 100 * 1.25) / 1e6)
    assert main.usd == pytest.approx((400 * 2.50 + 600 * 0.25 + 100 * 15.00) / 1e6)
    assert budget.spent_usd == pytest.approx(nano.usd + main.usd)


def test_repeat_calls_add_up_and_the_table_shows_the_cached_share():
    budget = RunBudget()
    agent = _agent("analyst", "gpt-5.4", budget)
    asyncio.run(agent.run("one"))
    asyncio.run(agent.run("two"))
    assert budget.by_agent["analyst", "gpt-5.4"].calls == 2
    assert "1,200 (60%)" in budget.table()


def test_table_of_a_run_that_never_called_a_model():
    assert "total" in RunBudget().table()
