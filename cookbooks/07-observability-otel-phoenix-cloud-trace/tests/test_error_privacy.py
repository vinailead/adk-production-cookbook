"""Error privacy tests for Recipe 07."""

from __future__ import annotations

from adk_resilience import ResilienceSettings
from fastapi.testclient import TestClient
from r07_observability.main import create_app


def test_r07_error_privacy() -> None:
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock", enable_chaos_headers=True)))
    res = client.post(
        "/agent/run",
        headers={"X-Simulate-Provider-Failure": "gemini,claude,ollama"},
        json={"message": "Check tracing error privacy"},
    )
    assert res.status_code == 200
    assert "providers_unavailable" in res.text
    assert "Traceback" not in res.text
