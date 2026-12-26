"""Week 4 · Step 1 📘: first trace. One agent, one tool, one tree of timed spans (book 4.10).

Start the local dashboard once (D50), bound to localhost because it has no login:
  docker run -d --name finsight-aspire -p 127.0.0.1:18888:18888 -p 127.0.0.1:4317:18889 \
    -e ASPIRE_DASHBOARD_UNSECURED_ALLOW_ANONYMOUS=true mcr.microsoft.com/dotnet/aspire-dashboard:latest
Then run this and open http://localhost:18888/traces
"""

import asyncio

from agent_framework import Agent
from agent_framework.observability import configure_otel_providers
from opentelemetry import trace

from finsight.config import CHEAP_MODEL
from finsight.llm import AGENT_DEFAULTS, get_client
from finsight.tools.calculator import calculator


async def main() -> None:
    # The whole setup: MAF already creates the spans, this gives them somewhere to go.
    configure_otel_providers(
        service_name="finsight-lesson",
        otlp_endpoint="http://localhost:4317",
        enable_sensitive_data=False,  # explicit: no prompt/answer text until we decide on it
    )
    agent = Agent(
        client=get_client(CHEAP_MODEL),
        name="analyst",
        instructions="You are a concise financial analyst. Use the calculator for every arithmetic step.",
        tools=[calculator],
        default_options=AGENT_DEFAULTS,
    )
    response = await agent.run(
        "Revenue was $18,902.1M and net income was $2,413.7M. What is the net margin in percent?"
    )
    print(response.text)
    # Spans are sent in batches in the background; flush so a short script doesn't exit first.
    print("spans delivered:", trace.get_tracer_provider().force_flush())


asyncio.run(main())
