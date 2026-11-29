"""Offline tests for Recipe 05 — Short-Term Thread Memory."""

from __future__ import annotations

import json

from adk_resilience import ResilienceSettings
from fastapi.testclient import TestClient
from r05_short_memory.main import create_app


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    cur = ""
    for line in raw.splitlines():
        if line.startswith("event: "):
            cur = line.removeprefix("event: ").strip()
        elif line.startswith("data: "):
            events.append((cur, json.loads(line.removeprefix("data: ").strip())))
    return events


def test_multi_turn_thread_memory_and_reset() -> None:
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock")))
    assert client.get("/").status_code == 200

    # Turn 1 establishes workspace tier & seats
    r1 = client.post(
        "/agent/run",
        json={"thread_id": "t-billing-1", "user_id": "alice", "message": "Our workspace is on Pro tier with 42 seats."},
    )
    assert r1.status_code == 200
    done1 = dict(_parse_sse(r1.text))["done"]
    assert done1["thread_state"]["workspace_tier"] == "Pro"
    assert done1["thread_state"]["seat_count"] == 42
    assert done1["thread_state"]["turn_count"] == 1

    # Turn 2 resolves "us" using earlier turn in same thread
    r2 = client.post(
        "/agent/run",
        json={"thread_id": "t-billing-1", "user_id": "alice", "message": "What overage rate applies to us if we add 10 seats next week?"},
    )
    assert r2.status_code == 200
    assert "$55/seat/month" in r2.text
    done2 = dict(_parse_sse(r2.text))["done"]
    assert done2["thread_state"]["turn_count"] == 2

    # Inspect thread
    insp = client.get("/threads/t-billing-1", params={"user_id": "alice"})
    assert insp.status_code == 200
    assert insp.json()["event_count"] >= 4

    # Reset thread
    d = client.delete("/threads/t-billing-1", params={"user_id": "alice"})
    assert d.status_code == 200
    assert d.json()["deleted"] is True
    assert client.get("/threads/t-billing-1", params={"user_id": "alice"}).status_code == 404
