"""Error privacy tests for Recipe 10."""

from __future__ import annotations

from adk_resilience import ResilienceSettings
from fastapi.testclient import TestClient
from r10_eval_gate.main import create_app


def test_r10_unknown_run_returns_clean_404() -> None:
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock")))
    res = client.get("/eval/runs/eval_does_not_exist")
    assert res.status_code == 404
    assert "Traceback" not in res.text
