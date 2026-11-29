"""Error privacy tests for Recipe 06."""

from __future__ import annotations

from adk_resilience import ResilienceSettings
from fastapi.testclient import TestClient
from r06_long_memory.main import create_app


def test_r06_error_privacy() -> None:
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock", enable_chaos_headers=True), db_path=":memory:"))
    res = client.post(
        "/agent/run",
        headers={"X-Simulate-Provider-Failure": "gemini,claude,ollama"},
        json={"message": "Recall preferences"},
    )
    assert res.status_code == 200
    assert "providers_unavailable" in res.text
    assert "Traceback" not in res.text
