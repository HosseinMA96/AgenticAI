"""Week 4 · Step 7 📘: patterns, then Azure, with a list of words that are never hidden (book Ch 13).

    uv run python lessons/w4_step7_keep_list.py     # about 2 cents at most
"""

import asyncio
import re

from pii_questions import CASES, FRESH, Case, score
from w4_step6_azure_pii import azure_entities, replace

from finsight.redact import redact

# Tenant and subscription IDs. Azure missed ours, but the shape never varies.
GUID = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.I)

# Never hidden. Whole matches only, so a customer called "Azure Coast Hotels" is still hidden.
KEEP = {w.casefold() for w in (
    "Microsoft", "Azure", "Microsoft 365", "Exchange Online", "Teams", "SharePoint", "Purview", "Microsoft Purview",
    "HIPAA", "GDPR", "ISO", "SOC", "EU",
)}
SKIP_CATEGORIES = {"PersonType"}  # roles such as "patient" or "boss" don't say who someone is


def should_hide(entity: dict) -> bool:
    return entity["category"] not in SKIP_CATEGORIES and entity["text"].casefold() not in KEEP


async def redact_layers(texts: list[str]) -> list[str]:
    # Patterns go first, so what they catch never leaves our process.
    texts = [GUID.sub("[ID]", redact(t)) for t in texts]
    found = await azure_entities(texts)
    return [replace(t, [e for e in entities if should_hide(e)]) for t, entities in zip(texts, found, strict=True)]


async def run(title: str, cases: list[Case]) -> None:
    print(f"\n{title}")
    score(await redact_layers([c.text for c in cases]), cases)


async def main() -> None:
    await run("1. The same ten questions", CASES)
    await run("2. Fresh questions, with products the list doesn't know", FRESH)


if __name__ == "__main__":
    asyncio.run(main())
