"""Typed messages that travel along the workflow's edges (D34).

Each one carries everything the next node needs, so no node reads another agent's conversation.
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from finsight.models import Answer, Route, Verdict
from finsight.redact import redact


class Step(BaseModel):
    """One agent call, for cost and debugging. Every message carries the steps so far, so the
    Report ends with a per-agent breakdown, and no node needs to read another's conversation."""
    agent: str
    model: str
    detail: str = ""  # e.g. which handoff agents answered: "quick" or "quick→deep"
    usage: dict = Field(default_factory=dict)  # MAF usage_details
    tools_used: list[str] = Field(default_factory=list)
    tool_log: list[dict] = Field(default_factory=list)  # evidence.tool_log: arguments and pages, for debugging
    limit_hit: bool = False  # D5
    unread_citations: list[int] = Field(default_factory=list)  # D30
    # Verifier steps only. The retry replaces the answer and the verdict, so this keeps what was rejected and why.
    checked_answer: str = ""
    checked_citations: list[int] = Field(default_factory=list)
    verdict: Verdict | None = None


class Question(BaseModel):
    """The workflow's input. Private details are removed as it is created, so no caller can forget (D57)."""
    doc_name: str
    question: str

    @field_validator("question")
    @classmethod
    def _redact(cls, text: str) -> str:
        return redact(text)


class Routed(BaseModel):
    question: Question
    route: Route
    steps: list[Step] = Field(default_factory=list)


class Draft(BaseModel):
    """One Research attempt. attempt counts from 1; a failed check allows one retry (D31)."""
    routed: Routed
    answer: Answer
    attempt: int
    steps: list[Step] = Field(default_factory=list)


class Checked(BaseModel):
    """The Verifier's result. A failed first attempt goes back to Research, carrying verdict.problem."""
    draft: Draft
    verdict: Verdict
    steps: list[Step] = Field(default_factory=list)


class ReviewRequest(BaseModel):
    """What the human sees: the answer, the Verifier's verdict, and why it came to a human (D41)."""
    checked: Checked
    reason: Literal["failed_twice", "low_confidence"] = "failed_twice"


class ReviewDecision(BaseModel):
    approved: bool
    note: str = ""


# Why a question's run ended (D46). Always set by code, never parsed from model text.
ExitReason = Literal["done", "needs_human", "oos", "budget", "timeout"]


class Report(BaseModel):
    """The workflow's output, one per question."""
    question: Question
    status: Literal["verified", "human_approved", "human_rejected", "oos"]
    route: Route
    answer: Answer | None = None  # None when oos: no research ran
    verdict: Verdict | None = None
    attempts: int = 0
    reviewer_note: str = ""
    steps: list[Step] = Field(default_factory=list)
