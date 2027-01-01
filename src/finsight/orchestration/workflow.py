"""The FinSight workflow (D31, D32, D34):

    Router ──oos──► out_of_scope ───────────────────────────────► (Report)
       └─lookup/analysis─► Research ─► Verifier ─supported──► report ──► (Report)
                              ▲           ├─failed, 1st try─┘ (back to Research, with the problem)
                              └───────────┘
                                          ├─failed, 2nd try─────────► human_review ─► report
                                          └─supported, low confidence─┘ (D41)

    uv run python -m finsight.orchestration.workflow <FILING_ID> "<question>"
    uv run python -m finsight.orchestration.workflow --resume     # answer a paused run from a new process
    uv run python -m finsight.orchestration.workflow --resume <CHECKPOINT_ID>   # an older one (refused if decided, D42)
    Add --trace to any of these to see the run at http://localhost:18888/traces, text included (D51),
    or --trace=azure to send it to Application Insights, metadata only (D52).

Each node calls an existing function and sends a typed message (messages.py), so every
agent sees only what it is handed. Checkpoints are written after each superstep.
"""

import asyncio
import sys
from pathlib import Path

from agent_framework import (
    Case, Default, Executor, FileCheckpointStorage, WorkflowBuilder, WorkflowContext, executor, handler,
    response_handler,
)
from agent_framework.exceptions import ChatClientException
from pydantic import ValidationError
from typing_extensions import Never

from finsight.agents.analyst import ask, build_analyst, edgar_stdio
from finsight.agents.router import build_router, route
from finsight.agents.verifier import build_verifier, verify
from finsight.config import ANALYSIS_REASONING, CHEAP_MODEL, MAIN_MODEL, RUN_HARD_TIMEOUT_S
from finsight.evidence import tool_log, unread_citations
from finsight.limits import limit_hit
from finsight.middleware.budget import BudgetExceeded, RunBudget
from finsight.middleware.cache_key import cache_key
from finsight.middleware.filing import check_filing, only_filing
from finsight.middleware.log import CALL_LOG, show_calls
from finsight.middleware.loop import LOOP_GUARD
from finsight.models import Verdict
from finsight.orchestration.concurrent import ask_concurrent, build_concurrent
from finsight.orchestration.decisions import AlreadyDecided, check, record
from finsight.orchestration.handoff import ask_handoff, build_handoff
from finsight.orchestration.maker_checker import ask_maker_checker, build_maker_checker
from finsight.orchestration.messages import (
    Checked, Draft, Question, Report, ReviewDecision, ReviewRequest, Routed, Step,
)
from finsight.telemetry import setup_azure_telemetry, setup_telemetry

CHECKPOINTS = Path(__file__).parents[3] / "checkpoints"  # gitignored
DECISIONS = CHECKPOINTS / "decisions"  # one file per answered review request (D42)

# Checkpoints are pickled, and MAF only unpickles listed types. A missing type fails
# silently (found in BcdrSequential), so every message type and everything inside it is listed.
CHECKPOINT_TYPES = [f"finsight.orchestration.messages:{n}" for n in (
    "Step", "Question", "Routed", "Draft", "Checked", "ReviewRequest", "ReviewDecision", "Report")
] + [f"finsight.models:{n}" for n in ("Answer", "Route", "Verdict")]


def _step(agent: str, model: str, response) -> Step:
    tools = [c.name for m in response.messages for c in m.contents if c.type == "function_call"]
    return Step(agent=agent, model=model, usage=dict(response.usage_details or {}), tools_used=tools)


class RouterNode(Executor):
    def __init__(self, middleware: list | None = None) -> None:
        super().__init__(id="router")
        self.agent = build_router(middleware=middleware)

    @handler
    async def run(self, q: Question, ctx: WorkflowContext[Routed]) -> None:
        response = await route(self.agent, q.doc_name, q.question)
        await ctx.send_message(Routed(question=q, route=response.value, steps=[_step("router", CHEAP_MODEL, response)]))


@executor(id="out_of_scope")
async def out_of_scope(m: Routed, ctx: WorkflowContext[Never, Report]) -> None:
    await ctx.yield_output(Report(question=m.question, status="oos", route=m.route, steps=m.steps))  # no research, no cost


class ResearchNode(Executor):
    def __init__(self, *tools, mode: str = "router", middleware: list | None = None, model: str = MAIN_MODEL,
                 retry_model: str | None = None) -> None:
        """tools: extra tools such as the edgar MCP. The single-agent baseline had edgar, so the
        fair comparison passes it too; leaving it out is a separate variant (TODO, Measure).
        mode: "router" = one analyst, the Router's label sets reasoning (D31);
              "handoff" = quick hands off to deep, the model decides (D36);
              "makerchecker" = analyst and a critic loop in a group chat;
              "concurrent" = 3 analysts, plain-code vote (D37).
        model: the analyst's model, "router" mode only.
        retry_model: answers instead when `model` was rejected or gave an invalid answer; None = the same model."""
        super().__init__(id="research")
        retry_model = retry_model or model
        if (model, retry_model) != (MAIN_MODEL, MAIN_MODEL) and mode != "router":
            raise ValueError("another research model only works with mode='router'")  # else its cost would be priced wrong
        self.tools, self.mode, self.middleware, self.model, self.retry_model = tools, mode, middleware, model, retry_model
        # One analyst per model; the same one twice when the models are equal.
        self.agents = {m: build_analyst(*tools, middleware=middleware, model=m) for m in {model, retry_model}} if mode == "router" else {}

    @handler
    async def first(self, m: Routed, ctx: WorkflowContext[Draft]) -> None:
        with only_filing(m.question.doc_name):
            try:
                await self._attempt(m, m.question.question, 1, m.steps, ctx, self.model)
            except ChatClientException as e:
                # The cheap model broke Answer's rules, so there is nothing to verify: go straight to the
                # stronger one. Still attempt 1, so a rejection gets its usual retry.
                # The broken call's cost is in the RunBudget but not in the steps: no response, no usage.
                if self.retry_model == self.model or not isinstance(e.__cause__, ValidationError):
                    raise
                await self._attempt(m, m.question.question, 1, m.steps, ctx, self.retry_model)

    @handler  # MAF picks the handler by message type: a Checked arriving here is a retry
    async def retry(self, c: Checked, ctx: WorkflowContext[Draft]) -> None:
        m = c.draft.routed
        prompt = (f"{m.question.question}\n\nA checker rejected your previous answer: {c.verdict.problem}\n"
                  "Look at the evidence again and answer.")
        try:
            with only_filing(m.question.doc_name):
                await self._attempt(m, prompt, 2, c.steps, ctx, self.retry_model)
        except ChatClientException as e:
            # Criticism can rattle the model into an answer that breaks Answer's rules (e.g. "not found"
            # plus a value; dev run workflow-edgar-r1, financebench_id_00591). A broken retry shouldn't
            # crash the question: keep the first answer. Anything else (e.g. a 429) still raises.
            if not isinstance(e.__cause__, ValidationError):
                raise
            await ctx.send_message(Draft(routed=m, answer=c.draft.answer, attempt=2, steps=c.steps))

    async def _attempt(self, m: Routed, prompt: str, attempt: int, steps: list[Step], ctx: WorkflowContext[Draft],
                       model: str) -> None:
        if self.mode == "handoff":
            # A fresh handoff workflow per attempt: its conversation is per-run state.
            answer, response, who = await ask_handoff(build_handoff(*self.tools, middleware=self.middleware), m.question.doc_name, prompt)
        elif self.mode == "makerchecker":
            answer, response, who = await ask_maker_checker(build_maker_checker(*self.tools, middleware=self.middleware), m.question.doc_name, prompt)
        elif self.mode == "concurrent":
            answer, response, who = await ask_concurrent(build_concurrent(*self.tools, middleware=self.middleware), m.question.doc_name, prompt)
        else:
            # The one place the label changes the path: analysis gets reasoning, lookup doesn't (D31).
            effort = ANALYSIS_REASONING if m.route.label == "analysis" else None
            response = await ask(self.agents[model], m.question.doc_name, prompt, reasoning=effort)
            answer, who = response.value, ""
        step = _step("research", model, response).model_copy(update={
            "detail": who, "limit_hit": limit_hit(response), "unread_citations": unread_citations(answer.citations, response),
            "tool_log": tool_log(response)})
        await ctx.send_message(Draft(routed=m, answer=answer, attempt=attempt, steps=[*steps, step]))


def _method_missing(d: Draft) -> bool:
    research = [st for st in d.steps if st.agent == "research"]  # the Verifier has a calculator too, so not just the last step
    used_calculator = bool(research) and "calculator" in research[-1].tools_used
    return d.answer.found and used_calculator and not (d.answer.method or "").strip()


class VerifierNode(Executor):
    def __init__(self, middleware: list | None = None) -> None:
        super().__init__(id="verifier")
        self.agent = build_verifier(middleware=middleware)

    @handler
    async def check(self, d: Draft, ctx: WorkflowContext[Checked]) -> None:
        q, steps = d.routed.question, d.steps
        step = Step(agent="verifier", model=MAIN_MODEL, detail="code check")  # replaced below if the model is called
        if not d.answer.citations:  # nothing to check, so no model call; it fails like any unsupported answer
            verdict = Verdict(check="No cited pages.", supported=False,
                              problem="The answer cites no pages. Find the pages that state it.")
        # D68: same idea, a rule code can check needs no model call. First attempt only: the calculator may have been
        # just a cross-check, and that shouldn't cost a human review.
        elif d.attempt == 1 and _method_missing(d):
            verdict = Verdict(check="Calculated, but no method given.", supported=False,
                              problem="You used the calculator but left `method` empty. State the formula you used.")
        else:
            response = await verify(self.agent, q.doc_name, q.question, d.answer)
            verdict, step = response.value, _step("verifier", MAIN_MODEL, response)
        steps = [*steps, step.model_copy(update={
            "checked_answer": d.answer.answer, "checked_citations": d.answer.citations, "verdict": verdict})]
        await ctx.send_message(Checked(draft=d, verdict=verdict, steps=steps))


class HumanReviewNode(Executor):
    def __init__(self) -> None:
        super().__init__(id="human_review")

    @handler
    async def ask_human(self, c: Checked, ctx: WorkflowContext) -> None:
        # Pauses the run. The caller answers with workflow.run(responses={request_id: ReviewDecision}).
        reason = "low_confidence" if c.verdict.supported else "failed_twice"
        await ctx.request_info(ReviewRequest(checked=c, reason=reason), ReviewDecision)

    @response_handler
    async def resolve(self, req: ReviewRequest, d: ReviewDecision, ctx: WorkflowContext[Report]) -> None:
        c = req.checked
        await ctx.send_message(Report(
            question=c.draft.routed.question, status="human_approved" if d.approved else "human_rejected",
            route=c.draft.routed.route, answer=c.draft.answer, verdict=c.verdict, attempts=c.draft.attempt,
            reviewer_note=d.note, steps=c.steps,
        ))


class ReportNode(Executor):
    """The single exit for answered questions, so later steps (saving, formatting) have one place to go."""

    def __init__(self) -> None:
        super().__init__(id="report")

    @handler
    async def verified(self, c: Checked, ctx: WorkflowContext[Never, Report]) -> None:
        d = c.draft
        await ctx.yield_output(Report(question=d.routed.question, status="verified", route=d.routed.route,
                                      answer=d.answer, verdict=c.verdict, attempts=d.attempt, steps=c.steps))

    @handler
    async def reviewed(self, r: Report, ctx: WorkflowContext[Never, Report]) -> None:
        await ctx.yield_output(r)


def build_workflow(*research_tools, research: str = "router", checkpoint_storage: FileCheckpointStorage | None = None,
                   budget: RunBudget | None = None, research_model: str = MAIN_MODEL, retry_model: str | None = None, cache_keys: bool = True):
    """research: see ResearchNode. With handoff, the Router still blocks oos.
    budget: one RunBudget shared by every agent in the graph, so it sees the whole question's
    spend (D39, D46 layer 3). Build one workflow (and one budget) per question: its clock starts
    when the budget is made.
    cache_keys: send prompt_cache_key (D62); off only to measure without it."""
    # One list, the same object everywhere. The log goes first (outermost), so it also sees calls the budget stops (D53).
    # The guards come after the budget, so refused calls still count against it and can't loop for free (D56).
    # The loop guard is outside the filing check, so asking for the same wrong filing again is a repeat too (D59).
    mw = [*CALL_LOG, *(budget.middleware() if budget else []), *LOOP_GUARD, check_filing,
          *([cache_key()] if cache_keys else [])]
    router, verifier = RouterNode(middleware=mw), VerifierNode(middleware=mw)
    research = ResearchNode(*research_tools, mode=research, middleware=mw, model=research_model, retry_model=retry_model)
    human, report = HumanReviewNode(), ReportNode()
    return (
        WorkflowBuilder(start_executor=router, name="finsight", checkpoint_storage=checkpoint_storage,
                        output_from=[out_of_scope, report])
        .add_switch_case_edge_group(router, [
            Case(condition=lambda m: m.route.label == "oos", target=out_of_scope),
            Default(target=research),
        ])
        .add_edge(research, verifier)
        .add_switch_case_edge_group(verifier, [
            # D41: the Verifier passing is not enough when the analyst itself says "low": that falls to a human.
            # Unproven: on dev the analyst said "low" on 0/42, so this edge never fired (D41 result). Kept as a free net.
            # (One switch can't have two cases pointing at the same node, so human is only the Default.)
            Case(condition=lambda c: c.verdict.supported and c.draft.answer.confidence != "low", target=report),
            Case(condition=lambda c: not c.verdict.supported and c.draft.attempt == 1, target=research),  # D31
            Default(target=human),  # failed twice, or supported with low confidence
        ])
        .add_edge(human, report)
        .build()
    )


def checkpoint_storage() -> FileCheckpointStorage:
    CHECKPOINTS.mkdir(exist_ok=True)
    return FileCheckpointStorage(CHECKPOINTS, allowed_checkpoint_types=CHECKPOINT_TYPES)


def _ask_reviewer(req: ReviewRequest) -> ReviewDecision:
    c = req.checked
    why = {"failed_twice": "Failed verification twice", "low_confidence": "Verified, but the analyst's confidence is low"}
    print(f"\n⚠️  {why[req.reason]}.\n  answer: {c.draft.answer.answer}\n  problem: {c.verdict.problem}")
    approved = input("  Approve? [y/N] ").strip().lower() == "y"
    return ReviewDecision(approved=approved, note=input("  Note: ").strip())


def _print_report(result) -> None:
    for e in result:
        if e.type == "executor_completed":
            print(f"  ✓ {e.executor_id}")
    print(result.get_outputs()[-1].model_dump_json(indent=2, exclude={"question", "steps"}))


async def _guarded(workflow, budget: RunBudget, **run_kwargs):
    """D46 layers 3-4 for CLI runs, as in evals.run: the budget is already in the agents;
    the hard timeout goes around each machine segment, never around a human's prompt."""
    try:
        return await asyncio.wait_for(workflow.run(**run_kwargs), RUN_HARD_TIMEOUT_S)
    except BudgetExceeded as e:
        sys.exit(f"stopped (budget): {e}")
    except TimeoutError:
        sys.exit(f"stopped (timeout): no result after {RUN_HARD_TIMEOUT_S:.0f} s")
    finally:  # a stopped or paused run cost money too
        print(f"\n{budget.table()}\n", file=sys.stderr)


async def _main(doc_name: str, question: str) -> None:
    budget = RunBudget.per_question()
    async with edgar_stdio() as edgar:
        workflow = build_workflow(edgar, checkpoint_storage=checkpoint_storage(), budget=budget)
        result = await _guarded(workflow, budget, message=Question(doc_name=doc_name, question=question))
        # A paused run returns with a pending request; answer it in the terminal and resume.
        # Ctrl-C at the prompt is fine: the pause is in the checkpoint, and --resume picks it up (lesson w3_step12).
        while requests := result.get_request_info_events():
            req = requests[0]
            decision = _ask_reviewer(req.data)
            budget.restart_clock()  # same question, so $ and tool calls carry on; the wait doesn't
            result = await _guarded(workflow, budget, responses={req.request_id: decision})
    _print_report(result)


async def _resume(checkpoint_id: str | None = None) -> None:
    """A new process answers a paused run (the latest by default). It rebuilds the same graph: MAF checks its hash."""
    storage = checkpoint_storage()
    saved = await (storage.load(checkpoint_id) if checkpoint_id else storage.get_latest(workflow_name="finsight"))
    if saved is None or not saved.pending_request_info_events:
        sys.exit("nothing is waiting for a reviewer")
    (request_id, event), = saved.pending_request_info_events.items()  # one question per run, so one request
    try:
        check(DECISIONS, request_id)  # before the prompt, so the reviewer's time isn't wasted
        decision = _ask_reviewer(event.data)
        record(DECISIONS, request_id, decision)  # claim first, then resume: a crash after this needs a manual fix
    except AlreadyDecided as e:
        sys.exit(f"refused: {e}")
    async with edgar_stdio() as edgar:
        # A new process can't know what the run spent before the pause, so this budget covers the rest only.
        budget = RunBudget.per_question()
        workflow = build_workflow(edgar, checkpoint_storage=storage, budget=budget)
        result = await _guarded(workflow, budget, checkpoint_id=saved.checkpoint_id, responses={request_id: decision})
    _print_report(result)


if __name__ == "__main__":
    args = sys.argv[1:]
    show_calls()
    if args[-1:] == ["--trace"]:
        args.pop()
        setup_telemetry(capture_content=True)  # local dashboard only
    elif args[-1:] == ["--trace=azure"]:
        args.pop()
        setup_azure_telemetry()
    if args[:1] == ["--resume"] and len(args) <= 2:
        asyncio.run(_resume(*args[1:]))
    elif len(args) == 2:
        asyncio.run(_main(*args))
    else:
        sys.exit('usage: python -m finsight.orchestration.workflow <FILING_ID> "<question>" [--trace[=azure]]  |  --resume [CHECKPOINT_ID] [--trace[=azure]]')
