"""Offline tests for Recipe 03 — Live Status & Web Grounding Across Failover."""

from __future__ import annotations

import json

from adk_resilience import ResilienceSettings
from fastapi.testclient import TestClient
from r03_grounding.main import create_app


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    cur_event = ""
    for line in raw.splitlines():
        if line.startswith("event: "):
            cur_event = line.removeprefix("event: ").strip()
        elif line.startswith("data: "):
            events.append((cur_event, json.loads(line.removeprefix("data: ").strip())))
    return events


def test_readyz_and_live_status_endpoint() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock"))
    client = TestClient(app)

    r_root = client.get("/")
    assert r_root.status_code == 200
    assert r_root.json()["recipe"] == "03-grounding-live-status"

    ready = client.get("/readyz").json()
    assert ready["status"] == "ready"
    assert ready["indexed_documents"] == 6
    assert ready["live_feed_version"].startswith("2026-")

    feed = client.get("/grounding/status").json()
    assert len(feed["incidents"]) >= 2
    assert len(feed["updates"]) >= 2


def test_hybrid_query_combines_live_status_and_static_kb() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock"))
    client = TestClient(app)

    res = client.post(
        "/agent/run",
        json={
            "message": "Is CloudPulse US-East API degraded right now, and would Pro workspaces qualify for SLA credits?"
        },
    )
    assert res.status_code == 200
    events = _parse_sse(res.text)
    sources = [data for name, data in events if name == "sources"][0]
    assert sources["grounding_mode"] == "hybrid"

    origins = {c["origin"] for c in sources["citations"]}
    assert "live_status" in origins
    assert "static_kb" in origins

    done = dict(events)["done"]
    assert done["grounding_mode"] == "hybrid"
    assert done["provider_used"] == "gemini"


def test_hybrid_grounding_survives_gemini_to_claude_failover() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock", enable_chaos_headers=True))
    client = TestClient(app)

    res = client.post(
        "/agent/run",
        headers={"X-Simulate-Provider-Failure": "gemini"},
        json={
            "message": "Is CloudPulse US-East API degraded right now, and would Pro workspaces qualify for SLA credits?"
        },
    )
    assert res.status_code == 200
    events = _parse_sse(res.text)
    done = dict(events)["done"]
    assert done["provider_used"] == "claude"
    assert done["failover_occurred"] is True
    assert done["grounding_mode"] == "hybrid"
    assert done["citation_count"] >= 2


def test_live_only_status_query() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock"))
    client = TestClient(app)

    res = client.post(
        "/agent/run",
        json={"message": "What is the current status of EU-West webhooks today?"},
    )
    assert res.status_code == 200
    events = _parse_sse(res.text)
    done = dict(events)["done"]
    assert done["grounding_mode"] == "live_only"
