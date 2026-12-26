"""D51: content capture is off by default and can't be sent off this machine."""

import pytest

from finsight import telemetry


@pytest.fixture
def configured(monkeypatch):
    for s in ("TRACES", "LOGS", "METRICS"):
        monkeypatch.delenv(f"OTEL_EXPORTER_OTLP_{s}_ENDPOINT", raising=False)
    calls = []
    monkeypatch.setattr(telemetry, "configure_otel_providers", lambda **kw: calls.append(kw))
    return calls


def test_content_off_by_default_even_if_env_says_on(configured, monkeypatch):
    monkeypatch.setenv("ENABLE_SENSITIVE_DATA", "true")
    telemetry.setup_telemetry()
    assert configured[0]["enable_sensitive_data"] is False  # explicit False, so MAF ignores the env


def test_content_allowed_locally(configured):
    telemetry.setup_telemetry(capture_content=True)
    assert configured[0]["enable_sensitive_data"] is True


@pytest.mark.parametrize("url", ["https://otel.example.com:4317", "http://localhost.example.com:4317"])
def test_content_refused_for_remote_endpoint(configured, url):
    with pytest.raises(ValueError):
        telemetry.setup_telemetry(url, capture_content=True)
    assert configured == []


def test_content_refused_when_env_redirects_a_signal(configured, monkeypatch):
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "https://otel.example.com:4317")
    with pytest.raises(ValueError):
        telemetry.setup_telemetry(capture_content=True)
    assert configured == []


def test_metadata_only_may_go_remote(configured):
    telemetry.setup_telemetry("https://otel.example.com:4317")
    assert configured[0]["enable_sensitive_data"] is False


def test_azure_never_gets_content(configured, monkeypatch):
    monkeypatch.setenv("ENABLE_SENSITIVE_DATA", "true")
    monkeypatch.setenv("APPLICATIONINSIGHTS_CONNECTION_STRING", "fake")
    monkeypatch.setattr(telemetry, "load_dotenv", lambda *a: None)
    monkeypatch.setattr(telemetry, "AzureMonitorTraceExporter", lambda **kw: "exporter")  # offline
    telemetry.setup_azure_telemetry()
    assert configured == [{"service_name": "finsight", "exporters": ["exporter"], "enable_sensitive_data": False}]
