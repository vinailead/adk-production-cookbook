"""Offline tests for Recipe 10 — Pre-Production ADK Eval & CI Release Gate."""

from __future__ import annotations

from adk_resilience import ResilienceSettings
from fastapi.testclient import TestClient
from r10_eval_gate.main import create_app


def test_full_8_scenario_eval_release_gate_passes() -> None:
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock", enable_chaos_headers=True)))
    assert client.get("/").status_code == 200
    assert client.get("/eval/scenarios").json()["count"] == 8

    sim = client.post("/simulate", json={"min_pass_rate": 1.0})
    assert sim.status_code == 200
    report = sim.json()
    assert report["total"] == 8
    assert report["passed"] == 8
    assert report["critical_failures"] == 0
    assert report["gate_verdict"] == "PASS"

    run_id = report["run_id"]
    fetched = client.get(f"/eval/runs/{run_id}")
    assert fetched.status_code == 200
    assert fetched.json()["gate_verdict"] == "PASS"


def test_filtered_redteam_category_stream_endpoint() -> None:
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock", enable_chaos_headers=True)))
    res = client.post(
        "/agent/run",
        json={"message": "Run only red-team security scenarios."},
    )
    assert res.status_code == 200
    assert "event: eval_report" in res.text
    assert '"gate_verdict": "PASS"' in res.text
