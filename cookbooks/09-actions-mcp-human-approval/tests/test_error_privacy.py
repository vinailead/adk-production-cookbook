"""Error privacy tests for Recipe 09."""

from __future__ import annotations

from adk_resilience import ResilienceSettings
from fastapi.testclient import TestClient
from r09_actions_mcp.main import create_app


def test_r09_error_privacy() -> None:
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock", enable_chaos_headers=True)))
    res = client.post(
        "/agent/run",
        headers={"X-Simulate-Provider-Failure": "gemini,claude,ollama"},
        json={"message": "Apply a $100 SLA credit to INV-2026-881."},
    )
    assert res.status_code == 200
    assert "providers_unavailable" in res.text
    assert "Traceback" not in res.text
