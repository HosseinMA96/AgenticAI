"""D62: calls that share a start share a key; other agents and other questions get their own."""

import asyncio

from agent_framework import (
    Agent, BaseChatClient, ChatMiddlewareLayer, ChatResponse, Content, FunctionInvocationLayer, Message,
)

from finsight.middleware.cache_key import cache_key
from finsight.middleware.log import CALL_LOG
from finsight.orchestration.workflow import build_workflow


class Client(FunctionInvocationLayer, ChatMiddlewareLayer, BaseChatClient):
    def __init__(self) -> None:
        super().__init__()
        self.model, self.keys = "gpt-5.4", []

    async def _inner_get_response(self, *, messages, stream, options, **kwargs):
        self.keys.append(options.get("prompt_cache_key"))
        done = any(c.type == "function_result" for m in messages for c in m.contents)
        content = Content.from_text("ok") if done else Content.from_function_call(call_id="c1", name="look", arguments={})
        return ChatResponse(messages=[Message(role="assistant", contents=[content])])


def look() -> str:
    """Look."""
    return "page"


def _keys(name: str, middleware) -> list[str]:
    client = Client()
    asyncio.run(Agent(client=client, name=name, tools=[look], middleware=[*CALL_LOG, middleware]).run("go"))
    return client.keys


def test_one_key_per_question_and_agent():
    question = cache_key()
    first, second = _keys("analyst", question)
    assert first == second and first.endswith("-analyst") and len(first) <= 64
    assert _keys("verifier", question)[0] != first
    assert _keys("analyst", cache_key())[0] != first


def test_every_workflow_agent_sends_it_unless_switched_off():
    def names(**kw):
        nodes = build_workflow(**kw).executors
        agents = [nodes["router"].agent, nodes["verifier"].agent, *nodes["research"].agents.values()]
        return [[getattr(m, "__name__", "") for m in a.middleware] for a in agents]
    assert all("add_cache_key" in n for n in names())
    assert not any("add_cache_key" in n for n in names(cache_keys=False))
