"""Error privacy & secret redaction tests for Recipe 01."""

from __future__ import annotations

from adk_resilience import ResilienceSettings
from fastapi.testclient import TestClient
from r01_foundation.main import create_app


def test_all_providers_failed_emits_privacy_safe_error() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock", enable_chaos_headers=True))
    client = TestClient(app)

    res = client.post(
        "/agent/run",
        headers={"X-Simulate-Provider-Failure": "gemini,claude,ollama"},
        json={"message": "Trigger total outage"},
    )
    assert res.status_code == 200
    assert "event: error" in res.text
    assert "providers_unavailable" in res.text
    assert "Traceback" not in res.text


def test_secret_in_prompt_is_redacted_before_streaming() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock"))
    client = TestClient(app)

    secret = "AIzaSySuperSecretLiveKey999999999999"
    res = client.post(
        "/agent/run",
        json={"message": f"My key is {secret}, can you help?"},
    )
    assert res.status_code == 200
    assert secret not in res.text
    assert "[REDACTED_GEMINI_KEY]" in res.text
