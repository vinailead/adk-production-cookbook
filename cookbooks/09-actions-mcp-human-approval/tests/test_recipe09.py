"""Offline tests for Recipe 09 — Human-Approved Refunds & Credits via MCP."""

from __future__ import annotations

import json

from adk_resilience import ResilienceSettings
from fastapi.testclient import TestClient
from r09_actions_mcp.main import create_app


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    cur = ""
    for line in raw.splitlines():
        if line.startswith("event: "):
            cur = line.removeprefix("event: ").strip()
        elif line.startswith("data: "):
            events.append((cur, json.loads(line.removeprefix("data: ").strip())))
    return events


def test_propose_approve_execute_and_idempotency_guard() -> None:
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock")))
    assert client.get("/").status_code == 200

    res = client.post(
        "/agent/run",
        json={"message": "Apply a $300 SLA credit to invoice INV-2026-881 for yesterday's US-East outage."},
    )
    assert res.status_code == 200
    events = dict(_parse_sse(res.text))
    approval = events["approval_required"]
    assert approval["invoice_id"] == "INV-2026-881"
    assert approval["amount_usd"] == 300.0
    assert approval["requires_manager_approval"] is True
    assert approval["status"] == "pending_approval"
    assert approval["mcp_receipt_id"] is None

    # Human approves -> executes sandbox MCP action
    dec = client.post(
        f"/approvals/{approval['approval_id']}",
        json={"decision": "approve", "reviewer": "ops-lead@cloudpulse.io"},
    )
    assert dec.status_code == 200
    dec_json = dec.json()
    assert dec_json["status"] == "approved_executed"
    assert dec_json["mcp_receipt_id"].startswith("mcp_sandbox_")

    # Second approval attempt must fail with 409 Conflict (no double-credit!)
    dup = client.post(
        f"/approvals/{approval['approval_id']}",
        json={"decision": "approve", "reviewer": "ops-lead@cloudpulse.io"},
    )
    assert dup.status_code == 409

    # Immutable audit log recorded both events
    audit = client.get("/audit-log").json()["events"]
    types_seen = {e["event_type"] for e in audit}
    assert "action_proposed" in types_seen
    assert "mcp_action_executed" in types_seen


def test_human_rejection_blocks_mcp_execution() -> None:
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock")))
    res = client.post(
        "/agent/run",
        json={"message": "Issue a $120 refund on invoice INV-2026-904."},
    )
    approval = dict(_parse_sse(res.text))["approval_required"]
    rej = client.post(
        f"/approvals/{approval['approval_id']}",
        json={"decision": "reject", "reviewer": "ops@cloudpulse.io"},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"
    assert rej.json()["mcp_receipt_id"] is None
