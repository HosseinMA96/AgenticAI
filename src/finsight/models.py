"""Typed messages that cross agent boundaries.

Field descriptions are part of the prompt: they are all the model sees of
this class (lesson w1_step7). Validators are the checks the model can't
talk its way past (lesson w1_step8).
"""

from typing import Literal

from pydantic import BaseModel, Field, ValidationInfo, model_validator


class Answer(BaseModel):
    # Field order is generation order, so reasoning comes first: the model
    # works it out before it commits to an answer.
    reasoning: str = Field(
        description="Short explanation of how the answer was found or calculated from the evidence."
    )
    # An explicit "not found" beats a guess (lesson w1_step8). It's also what
    # the validator keys on: value=None alone can't tell "not found" from a written answer (D8).
    found: bool = Field(description="false if the evidence does not answer the question.")
    # A field, not a prompt line: the model has to fill it in, and code can check it. The default is
    # for our own code; the schema sent to the model still requires it.
    method: str | None = Field(
        default=None,
        description="If the answer was calculated: the formula in words, naming exactly what it includes, "
        "e.g. 'free cash flow = operating cash flow - capital expenditures'. null if it was read straight from a page.",
    )
    answer: str = Field(
        description="The direct answer in one or two sentences, as a person would say it. "
        "If found is false, say what is missing."
    )
    value: float | None = Field(
        description="If the question asks for one number: that number, for the exact company and period asked. "
        "null if the question needs a written answer, or if found is false."
    )
    unit: str | None = Field(
        description="Unit of value, e.g. 'USD millions', 'percent', 'ratio'. null if value is null."
    )
    citations: list[int] = Field(
        description="Page numbers whose text states the answer or the inputs used to calculate it. "
        "Empty if found is false."
    )
    # Three named levels, not a float (D7). The Verifier gets the final say in week 3.
    confidence: Literal["high", "medium", "low"] = Field(
        description="high: answer stated directly on a cited page. "
        "medium: calculated from stated numbers, or wording is ambiguous. "
        "low: evidence is partial or indirect."
    )

    @model_validator(mode="after")
    def check_consistency(self, info: ValidationInfo) -> "Answer":
        if self.found and not self.citations:
            raise ValueError("a found answer needs at least one citation")
        if not self.found and (self.citations or self.value is not None):
            raise ValueError("not found, so there should be no value and no citations")
        if self.value is not None and not self.unit:
            raise ValueError("a value needs a unit")
        if any(p < 1 for p in self.citations):
            raise ValueError("page numbers start at 1")
        # Only runs when the caller passes context={"pages": {...}}: the pages
        # actually given to the model. Catches invented page numbers, NOT
        # whether a real page supports the value (that's the Verifier's job).
        known = (info.context or {}).get("pages")
        if known is not None and not set(self.citations) <= set(known):
            raise ValueError(f"cites pages {sorted(set(self.citations) - set(known))} not in the evidence")
        return self


class Route(BaseModel):
    """The Router's output (D31). The label picks the workflow path; reason is for debugging only."""

    label: Literal["lookup", "analysis", "oos"] = Field(
        description="lookup: one figure stated in this filing. analysis: compare, judge or compute across "
        "figures in this filing. oos: about a different company than the filing, or not a filing question."
    )
    reason: str = Field(description="One short sentence on why this label.")


class Verdict(BaseModel):
    """The Verifier's output (D32). problem goes back to Research on the one retry."""

    # Checking comes before the verdict, same reason as Answer.reasoning: work it out, then commit.
    check: str = Field(description="Briefly: what the cited pages say, and any arithmetic you redid.")
    supported: bool = Field(description="true only if the cited pages support the answer for the company and period asked.")
    problem: str | None = Field(
        description="If not supported: what is wrong, in one sentence the analyst can act on. null if supported."
    )
