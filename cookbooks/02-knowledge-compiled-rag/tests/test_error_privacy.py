"""Error privacy tests for Recipe 02."""

from __future__ import annotations

from adk_resilience import ResilienceSettings
from fastapi.testclient import TestClient
from r02_knowledge.main import create_app


def test_error_privacy_on_total_provider_outage() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock", enable_chaos_headers=True))
    client = TestClient(app)

    res = client.post(
        "/agent/run",
        headers={"X-Simulate-Provider-Failure": "gemini,claude,ollama"},
        json={"message": "What is the refund window for annual invoices?"},
    )
    assert res.status_code == 200
    assert "providers_unavailable" in res.text
    assert "Traceback" not in res.text
