"""Offline tests for Recipe 04 — Deterministic Routing & ADK Workflow Agents."""

from __future__ import annotations

import json

from adk_resilience import ResilienceSettings
from fastapi.testclient import TestClient
from r04_orchestration.main import create_app


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    cur_event = ""
    for line in raw.splitlines():
        if line.startswith("event: "):
            cur_event = line.removeprefix("event: ").strip()
        elif line.startswith("data: "):
            events.append((cur_event, json.loads(line.removeprefix("data: ").strip())))
    return events


def test_direct_policy_route() -> None:
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock")))
    assert client.get("/").status_code == 200

    res = client.post(
        "/agent/run",
        json={"message": "Explain the difference between Pro and Enterprise SLA credits."},
    )
    assert res.status_code == 200
    events = _parse_sse(res.text)
    route = dict(events)["route"]
    assert route["route"] == "direct_policy"
    assert route["token_cap"] == 256
    assert dict(events)["done"]["route"] == "direct_policy"


def test_deliberate_parallel_sequential_route() -> None:
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock")))

    res = client.post(
        "/agent/run",
        json={"message": "Is US-East API degraded right now, and what SLA credit applies to Pro workspaces?"},
    )
    assert res.status_code == 200
    events = _parse_sse(res.text)
    route = dict(events)["route"]
    assert route["route"] == "deliberate_parallel"
    assert "synthesizer_agent" in route["agents_invoked"]
    assert dict(events)["done"]["citation_count"] >= 2
    assert "Orchestrated Synthesis" in res.text


def test_direct_status_route_with_failover() -> None:
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock", enable_chaos_headers=True)))
    res = client.post(
        "/agent/run",
        headers={"X-Simulate-Provider-Failure": "gemini"},
        json={"message": "Check EU-West webhook status today."},
    )
    assert res.status_code == 200
    events = _parse_sse(res.text)
    assert dict(events)["route"]["route"] == "direct_status"
    assert dict(events)["done"]["provider_used"] == "claude"
    assert dict(events)["done"]["failover_occurred"] is True
