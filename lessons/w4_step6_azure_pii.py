"""Week 4 · Step 6 📘: Azure's PII detection next to our patterns (book Ch 13).

Same ten made-up questions, two detectors. Azure runs on the Foundry resource we already have:
one text record per question, so a run costs about 1 cent at most.

    uv run python lessons/w4_step6_azure_pii.py
"""

import asyncio
import os

import aiohttp
from dotenv import load_dotenv
from pii_questions import CASES, score

from finsight.llm import _ROOT_ENV
from finsight.redact import redact


async def azure_entities(texts: list[str]) -> list[list[dict]]:
    """What Azure found in each text: a list of {text, category, offset, length, confidenceScore}."""
    load_dotenv(_ROOT_ENV)
    url = os.environ["AZURE_OPENAI_ENDPOINT"].rstrip("/") + "/language/:analyze-text"
    headers = {"Ocp-Apim-Subscription-Key": os.environ["AZURE_OPENAI_API_KEY"]}
    found: list[list[dict]] = []
    async with aiohttp.ClientSession(headers=headers) as session:
        for start in range(0, len(texts), 5):  # the service takes at most 5 documents per call
            docs = [{"id": str(i), "language": "en", "text": t} for i, t in enumerate(texts[start:start + 5])]
            body = {
                "kind": "PiiEntityRecognition",
                # Offsets in Python's own units, so our slicing is right. loggingOptOut: Azure keeps no copy.
                "parameters": {"modelVersion": "latest", "loggingOptOut": True, "stringIndexType": "UnicodeCodePoint"},
                "analysisInput": {"documents": docs},
            }
            async with session.post(url, params={"api-version": "2026-05-01"}, json=body) as r:
                r.raise_for_status()
                results = (await r.json())["results"]
            if results["errors"]:  # never carry on with a text that wasn't checked
                raise RuntimeError(f"Azure could not check {len(results['errors'])} question(s)")
            found += [d["entities"] for d in sorted(results["documents"], key=lambda d: int(d["id"]))]
    return found


def replace(text: str, entities: list[dict]) -> str:
    for e in sorted(entities, key=lambda e: e["offset"], reverse=True):  # from the end, so offsets stay valid
        text = text[:e["offset"]] + f"[{e['category']}]" + text[e["offset"] + e["length"]:]
    return text


async def main() -> None:
    texts = [c.text for c in CASES]
    print("\n1. Our patterns")
    score([redact(t) for t in texts])
    print("\n2. Azure PII detection, default settings")
    score([replace(t, e) for t, e in zip(texts, await azure_entities(texts))])


if __name__ == "__main__":
    asyncio.run(main())
