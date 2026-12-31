"""The cache log knows what each call could have reused, so a miss isn't confused with a first read."""

import asyncio

from agent_framework import (
    Agent, BaseChatClient, ChatMiddlewareLayer, ChatResponse, Content, FunctionInvocationLayer, Message,
)

from evals.cache_log import CacheLogBudget, reusable
from finsight.middleware.log import CALL_LOG


class TwoTurns(FunctionInvocationLayer, ChatMiddlewareLayer, BaseChatClient):
    """Calls the tool, then answers. Reports 2,000 input tokens on the first call and 3,000 on the second."""

    def __init__(self) -> None:
        super().__init__()
        self.model = "gpt-5.4"

    async def _inner_get_response(self, *, messages, stream, options, **kwargs):
        done = any(c.type == "function_result" for m in messages for c in m.contents)
        content = Content.from_text("ok") if done else Content.from_function_call(call_id="c1", name="look", arguments={})
        return ChatResponse(messages=[Message(role="assistant", contents=[content])],
                            usage_details={"input_token_count": 3000 if done else 2000, "output_token_count": 5})


def look() -> str:
    """Look."""
    return "page"


def _run(budget: CacheLogBudget) -> None:
    agent = Agent(client=TwoTurns(), name="analyst", instructions="x", tools=[look],
                  middleware=[*CALL_LOG, *budget.middleware()])
    asyncio.run(agent.run("go"))


def test_the_second_call_could_reuse_the_first():
    budget = CacheLogBudget.per_question()
    _run(budget)
    assert [c["reusable"] for c in budget.calls] == [0, 1920]  # 2,000 rounded down to a step of 128


def test_a_changed_start_or_a_short_call_leaves_nothing_to_reuse():
    assert reusable(["new head", "a", "b"], [(["head", "a"], 5000)]) == 0
    assert reusable(["head", "a", "b"], [(["head", "a"], 1000)]) == 0
