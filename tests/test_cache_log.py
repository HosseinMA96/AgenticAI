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
        self.model, self.keys = "gpt-5.4", []

    async def _inner_get_response(self, *, messages, stream, options, **kwargs):
        self.keys.append(options.get("prompt_cache_key"))
        done = any(c.type == "function_result" for m in messages for c in m.contents)
        content = Content.from_text("ok") if done else Content.from_function_call(call_id="c1", name="look", arguments={})
        return ChatResponse(messages=[Message(role="assistant", contents=[content])],
                            usage_details={"input_token_count": 3000 if done else 2000, "output_token_count": 5})


def look() -> str:
    """Look."""
    return "page"


def _run(budget: CacheLogBudget) -> TwoTurns:
    client = TwoTurns()
    agent = Agent(client=client, name="analyst", instructions="x", tools=[look],
                  middleware=[*CALL_LOG, *budget.middleware()])
    asyncio.run(agent.run("go"))
    return client


def test_the_second_call_could_reuse_the_first():
    budget = CacheLogBudget.per_question()
    client = _run(budget)
    assert [c["reusable"] for c in budget.calls] == [0, 1920]  # 2,000 rounded down to a step of 128
    assert client.keys == [None, None]


def test_the_key_is_sent_and_stays_the_same_within_a_question():
    budget = CacheLogBudget.per_question()
    budget.use_cache_key()
    keys = _run(budget).keys
    assert keys[0] and keys[0] == keys[1] and len(keys[0]) <= 64


def test_a_changed_start_or_a_short_call_leaves_nothing_to_reuse():
    assert reusable(["new head", "a", "b"], [(["head", "a"], 5000)]) == 0
    assert reusable(["head", "a", "b"], [(["head", "a"], 1000)]) == 0
