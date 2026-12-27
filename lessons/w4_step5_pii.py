"""Week 4 · Step 5 📘: where a user's email address ends up (book 4.9).

A made-up email goes into a tiny two-node workflow with checkpoints on. The "model" is a stub that
records what it was sent. No Azure calls.
"""

import asyncio
import re
import shutil
from pathlib import Path

from agent_framework import (
    Agent, BaseChatClient, ChatContext, ChatMiddlewareLayer, ChatResponse, Content, FileCheckpointStorage, Message,
    WorkflowBuilder, WorkflowContext, chat_middleware, executor,
)
from typing_extensions import Never

from finsight.orchestration.messages import Question

CHECKPOINTS = Path(__file__).parent / "_out" / "checkpoints_w4_step5"
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
QUESTION = Question(doc_name="ADOBE_2017_10K",
                    question="I'm Jane, jane@example.com. What was the operating cash flow ratio?")


class StubModel(ChatMiddlewareLayer, BaseChatClient):
    def __init__(self) -> None:
        super().__init__()
        self.saw = ""

    async def _inner_get_response(self, *, messages, stream, options, **kwargs):
        self.saw = "\n".join(m.text for m in messages)
        return ChatResponse(messages=[Message(role="assistant", contents=[Content.from_text("0.83")])])


@chat_middleware
async def redact_for_model(context: ChatContext, call_next) -> None:
    # New messages, not edits: the originals may be shared with the rest of the app.
    # This demo only sends text; real code must also keep images and tool results.
    context.messages = [Message(role=m.role, contents=[Content.from_text(EMAIL.sub("[EMAIL]", m.text))])
                        for m in context.messages]
    await call_next()


async def ask(title: str, middleware: list) -> None:
    shutil.rmtree(CHECKPOINTS, ignore_errors=True)  # only this lesson's own folder
    model = StubModel()
    agent = Agent(client=model, name="demo", middleware=middleware)

    @executor(id="research")
    async def research(q: Question, ctx: WorkflowContext[Question]) -> None:
        await agent.run(q.question)
        await ctx.send_message(q)  # like our real messages, which carry the question along

    @executor(id="report")
    async def report(q: Question, ctx: WorkflowContext[Never, str]) -> None:
        await ctx.yield_output("0.83")

    storage = FileCheckpointStorage(CHECKPOINTS, allowed_checkpoint_types=["finsight.orchestration.messages:Question"])
    workflow = (WorkflowBuilder(start_executor=research, name="pii", checkpoint_storage=storage, output_from=[report])
                .add_edge(research, report).build())
    await workflow.run(QUESTION)

    # Load them the way a resume would: on disk the messages are encoded, so searching the raw files can miss text.
    saved = await storage.list_checkpoints(workflow_name="pii")
    leaks = sum(bool(EMAIL.search(repr(c))) for c in saved)
    print(f"\n{title}\n  model saw: {model.saw}\n  checkpoints containing the email: {leaks} of {len(saved)}")


async def main() -> None:
    await ask("1. No protection", [])
    await ask("2. Redact just before the model", [redact_for_model])


if __name__ == "__main__":
    asyncio.run(main())
