"""Offline integration tests for Recipe 01 — Foundation & Multi-Provider Failover."""

from __future__ import annotations

import json

from adk_resilience import ResilienceSettings
from fastapi.testclient import TestClient
from r01_foundation.main import create_app


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    cur_event = ""
    for line in raw.splitlines():
        if line.startswith("event: "):
            cur_event = line.removeprefix("event: ").strip()
        elif line.startswith("data: "):
            payload = json.loads(line.removeprefix("data: ").strip())
            events.append((cur_event, payload))
    return events


def test_health_ready_providers_and_metrics() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock"))
    client = TestClient(app)

    r_root = client.get("/")
    assert r_root.status_code == 200
    assert r_root.json()["recipe"] == "01-foundation-resilient-adk"

    r_health = client.get("/healthz")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"
    assert r_health.headers["x-content-type-options"] == "nosniff"
    assert "x-request-id" in r_health.headers

    r_ready = client.get("/readyz")
    assert r_ready.status_code == 200
    assert r_ready.json()["status"] == "ready"
    assert r_ready.json()["healthy_providers"] >= 2

    r_prov = client.get("/providers")
    assert r_prov.status_code == 200
    names = [p["name"] for p in r_prov.json()["providers"]]
    assert names == ["gemini", "claude", "ollama"]

    r_metrics = client.get("/metrics")
    assert r_metrics.status_code == 200
    assert "adk_http_requests_total" in r_metrics.text


def test_agent_run_streams_sse_from_primary() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock"))
    client = TestClient(app)

    res = client.post(
        "/agent/run",
        json={"message": "How does CloudPulse handle SLA uptime credits?"},
    )
    assert res.status_code == 200
    events = _parse_sse(res.text)
    event_names = [e[0] for e in events]

    assert "status" in event_names
    assert "token" in event_names
    assert "budget" in event_names
    assert "done" in event_names
    assert "provider_failover" not in event_names

    done = dict(events)["done"]
    assert done["provider_used"] == "gemini"
    assert done["failover_occurred"] is False


def test_chaos_header_triggers_live_failover_and_prometheus_counter() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock", enable_chaos_headers=True))
    client = TestClient(app)

    res = client.post(
        "/agent/run",
        headers={"X-Simulate-Provider-Failure": "gemini"},
        json={"message": "Explain failover behavior during a Gemini outage."},
    )
    assert res.status_code == 200
    events = _parse_sse(res.text)
    failovers = [data for name, data in events if name == "provider_failover"]
    assert len(failovers) == 1
    assert failovers[0]["from_provider"] == "gemini"
    assert failovers[0]["to_provider"] == "claude"
    assert failovers[0]["reason"] == "http_503"

    done = dict(events)["done"]
    assert done["provider_used"] == "claude"
    assert done["failover_occurred"] is True

    metrics_text = client.get("/metrics").text
    assert 'adk_provider_failovers_total{from_provider="gemini"' in metrics_text


def test_rate_limit_blocks_excess_requests() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock", rate_limit_max_requests=2))
    client = TestClient(app)

    assert client.post("/agent/run", json={"message": "first"}).status_code == 200
    assert client.post("/agent/run", json={"message": "second"}).status_code == 200
    third = client.post("/agent/run", json={"message": "third"})
    assert third.status_code == 429
