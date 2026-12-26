"""Where FinSight's traces go, and whether they contain text (D50, D51, D52).

MAF creates the spans; this only picks the destination and the content switch.
Content = prompts, answers, tool arguments and results. It is off unless asked for,
and refused for anything but this machine.

Still recorded with content off: token counts, timings, tool names and schemas, and
workflow error messages. So never put secrets or document text in an exception message.
"""

import os
from urllib.parse import urlsplit

from agent_framework.observability import configure_otel_providers
from azure.monitor.opentelemetry.exporter import AzureMonitorTraceExporter
from dotenv import load_dotenv

from finsight.llm import _ROOT_ENV

LOCAL_OTLP = "http://localhost:4317"  # the Aspire dashboard container (lessons/w4_step1_first_trace.py)
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _destinations(endpoint: str) -> list[str]:
    # The standard per-signal variables beat our endpoint argument, so they count as destinations too.
    per_signal = [os.getenv(f"OTEL_EXPORTER_OTLP_{s}_ENDPOINT") for s in ("TRACES", "LOGS", "METRICS")]
    return [endpoint, *filter(None, per_signal)]


def setup_telemetry(endpoint: str = LOCAL_OTLP, *, capture_content: bool = False) -> None:
    """Call once per process, before the first agent runs."""
    if capture_content:
        remote = [d for d in _destinations(endpoint) if urlsplit(d).hostname not in _LOCAL_HOSTS]
        if remote:
            raise ValueError("content capture is only allowed to a local endpoint (D51)")
    # Passed explicitly either way: with None, MAF would read ENABLE_SENSITIVE_DATA from the environment.
    configure_otel_providers(service_name="finsight", otlp_endpoint=endpoint, enable_sensitive_data=capture_content)


def setup_azure_telemetry() -> None:
    """Traces to Application Insights (D52). No content switch here on purpose: the cloud gets metadata only."""
    load_dotenv(_ROOT_ENV)
    exporter = AzureMonitorTraceExporter(connection_string=os.environ["APPLICATIONINSIGHTS_CONNECTION_STRING"])
    configure_otel_providers(service_name="finsight", exporters=[exporter], enable_sensitive_data=False)
