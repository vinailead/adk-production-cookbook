"""Offline tests for Recipe 06 — Durable Customer Memory & Tenant Isolation."""

from __future__ import annotations

import json
from pathlib import Path

from adk_resilience import ResilienceSettings
from fastapi.testclient import TestClient
from r06_long_memory.main import create_app


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    cur = ""
    for line in raw.splitlines():
        if line.startswith("event: "):
            cur = line.removeprefix("event: ").strip()
        elif line.startswith("data: "):
            events.append((cur, json.loads(line.removeprefix("data: ").strip())))
    return events


def test_cross_thread_memory_persistence_and_tenant_isolation(tmp_path: Path) -> None:
    db_file = str(tmp_path / "r06_test.db")
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock"), db_path=db_file))
    assert client.get("/").status_code == 200

    # Thread 1: Alice stores a billing preference
    r1 = client.post(
        "/agent/run",
        json={
            "user_id": "alice",
            "thread_id": "thread-1",
            "message": "Remember that our billing contact prefers annual PO invoices with Net-30 terms.",
        },
    )
    assert r1.status_code == 200
    assert dict(_parse_sse(r1.text))["done"]["stored_memory_count"] == 1

    # Thread 2 (brand new thread): Alice recalls her saved preference
    r2 = client.post(
        "/agent/run",
        json={
            "user_id": "alice",
            "thread_id": "thread-2-brand-new",
            "message": "Summarize our saved account billing preferences.",
        },
    )
    assert r2.status_code == 200
    assert "Net-30" in r2.text

    # Tenant isolation: Bob sees zero of Alice's memories
    bob_mem = client.get("/memories/bob").json()
    assert bob_mem["count"] == 0

    # Erasure endpoint works cleanly
    del_res = client.delete("/memories/alice").json()
    assert del_res["deleted_count"] == 1
    assert client.get("/memories/alice").json()["count"] == 0
