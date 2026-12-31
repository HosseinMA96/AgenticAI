"""Week 4 · Step 13 📘: observation masking: keep the conversation, remove old tool results (book 4.12).

Same question and one-search-at-a-time rule as step 12. Only the newest tool result stays in full. Four runs:
  1. masking: an old result becomes a short note saying which pages were read
  2. MAF's ToolResultCompactionStrategy: an old result is cut to its first 4,096 characters
  3. masking, plus one rule: write down the figures you found before the next tool call
  4. the same as 3, without the Answer schema: with the schema on, the model skipped the notes
Compare each answer's cash flow with page 61: 2,912,853. Paid: roughly 20-25¢.

    uv run python lessons/w4_step13_masking.py
"""

import asyncio
import re

from agent_framework import Content, Message, ToolResultCompactionStrategy

from w4_step12_truncation import run

WRITE_DOWN = ("\n\nOlder search results are removed from this conversation. Before every tool call, first write one line "
              "with each figure you have found so far and its page number.")


async def mask_old_results(messages: list[Message]) -> bool:
    """A strategy is just a function that edits the list. MAF 1.20 has no plain masking, so this is ours."""
    results = [i for i, m in enumerate(messages) if m.contents and m.contents[0].type == "function_result"]
    changed = False
    for i in results[:-1]:  # all but the newest
        old = messages[i].contents[0]
        pages = re.findall(r"\[page (\d+)\]", str(old.result))
        if not pages:  # already masked, or small (a calculator result)
            continue
        note = f"[Removed to save space. You already read pages {', '.join(pages)}. Search again if you need the text.]"
        # Same call_id: every tool call must keep a result, or the API rejects the conversation.
        messages[i] = Message(role="tool", contents=[Content.from_function_result(call_id=old.call_id, result=note)])
        changed = True
    return changed


async def main() -> None:
    for text in await asyncio.gather(
        run("1. Masking: a note instead of the pages", mask_old_results),
        run("2. MAF: the first 4,096 characters", ToolResultCompactionStrategy(keep_last_tool_call_groups=1)),
        run("3. Masking, and the model writes figures down", mask_old_results, WRITE_DOWN),
        run("4. The same, without the Answer schema", mask_old_results, WRITE_DOWN, schema=False),
    ):
        print(text)


if __name__ == "__main__":
    asyncio.run(main())
