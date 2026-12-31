"""Send prompt_cache_key, so Azure routes related calls to the server that already holds their text (D62).

Caching itself is automatic; the key only makes a hit more likely. One key per question and agent,
because those are the calls that start with the same text. A random id: it goes to Azure, so no user data.
"""

import uuid

from agent_framework import ChatContext, chat_middleware

from finsight.middleware.log import current_agent


def cache_key():
    """Make one per question. The agent's name comes from the call log's agent layer (D53)."""
    run_id = uuid.uuid4().hex[:16]

    @chat_middleware
    async def add_cache_key(context: ChatContext, call_next) -> None:
        # A new dict: the tool loop reuses the old one between calls.
        context.options = {**(context.options or {}), "prompt_cache_key": f"{run_id}-{current_agent.get()}"}
        await call_next()

    return add_cache_key
