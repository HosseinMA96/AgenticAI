"""D57: a question is cleaned as it is created, so every later copy is clean. Offline."""

import asyncio
from types import SimpleNamespace

import pytest

from finsight.models import Answer, Route, Verdict
from finsight.orchestration import workflow as wf
from finsight.orchestration.messages import Question
from finsight.redact import redact

PRIVATE = "Mail jane@example.com or call +1 425 555 0100. What was the ratio?"


@pytest.mark.parametrize("text, clean", [
    ("jane.doe+x@mail.example.co.uk?", "[EMAIL]?"),
    ("Call (425) 555-0100.", "Call [PHONE]."),
    ("Call 425-555-0100 now", "Call [PHONE] now"),
    ("Call +47 22 55 01 00 now", "Call [PHONE] now"),
])
def test_hides_emails_and_phones(text, clean):
    assert redact(text) == clean


@pytest.mark.parametrize("text", [
    "Was FY2017 revenue $7,301,505 thousand, up from 5854430?",
    "Compare 2015, 2016 and 2017-2018 margins: 25.5% vs +12.3%.",
    "Is $123 456 7890 or 100-200 right?",
    "I'm Jane from Contoso.",  # known limit: patterns can't see names
])
def test_leaves_everything_else(text):
    assert redact(text) == text


def test_model_and_checkpoints_never_get_the_original(monkeypatch, tmp_path):
    """The lesson's leak (w4_step5_pii), checked on the real graph with stub agents."""
    seen = []
    values = {
        "route": Route(label="lookup", reason="r"),
        "ask": Answer(reasoning="r", found=True, answer="0.83", value=0.83, unit="ratio", citations=[57], confidence="high"),
        "verify": Verdict(check="c", supported=True, problem=None),
    }

    def stub(value):
        async def call(*args, **kwargs):
            seen.append(repr(args))
            return SimpleNamespace(value=value, messages=[], usage_details={})
        return call

    for name in ("build_router", "build_analyst", "build_verifier"):
        monkeypatch.setattr(wf, name, lambda *a, **k: None)
    for name, value in values.items():
        monkeypatch.setattr(wf, name, stub(value))

    async def run():
        storage = wf.FileCheckpointStorage(tmp_path, allowed_checkpoint_types=wf.CHECKPOINT_TYPES)
        workflow = wf.build_workflow(checkpoint_storage=storage)
        await workflow.run(Question(doc_name="ADOBE_2017_10K", question=PRIVATE))
        return [repr(c) for c in await storage.list_checkpoints(workflow_name="finsight")]

    saved = asyncio.run(run())
    assert len(seen) == 3 and any("[EMAIL]" in c for c in saved)  # the question did reach both places
    for text in seen + saved:
        assert "jane@" not in text and "555 0100" not in text
