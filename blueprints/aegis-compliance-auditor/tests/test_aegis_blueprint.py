"""Offline tests for Blueprint 02 — Aegis Dual-Runtime (Google ADK + LangGraph) Compliance Auditor."""

from __future__ import annotations

import json

import pytest
from adk_resilience import ResilienceSettings
from bp_aegis_auditor.main import create_app
from fastapi.testclient import TestClient


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    cur = ""
    for line in raw.splitlines():
        if line.startswith("event: "):
            cur = line.removeprefix("event: ").strip()
        elif line.startswith("data: "):
            events.append((cur, json.loads(line.removeprefix("data: ").strip())))
    return events


@pytest.mark.parametrize("runtime", ["google-adk", "langgraph"])
def test_four_stage_benchmark_proves_prototype_to_production_progression(runtime: str) -> None:
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock", enable_chaos_headers=True)))
    assert client.get("/").status_code == 200
    assert client.get("/sops").json()["count"] == 8
    assert client.get("/frameworks").json()["count"] == 7
    assert len(client.get("/stages").json()["stages"]) == 4

    bench = client.post("/benchmark/stages", json={"runtime": runtime})
    assert bench.status_code == 200
    data = bench.json()
    assert data["runtime"] == runtime
    by_stage = {s["stage_id"]: s for s in data["stages"]}

    # Quantitative Prototype -> Production progression!
    assert by_stage["01_prototype"]["passed"] < by_stage["02_grounded"]["passed"]
    assert by_stage["02_grounded"]["passed"] < by_stage["03_optimized"]["passed"]
    assert by_stage["03_optimized"]["passed"] < by_stage["04_production"]["passed"]
    assert by_stage["04_production"]["passed"] == 6
    assert by_stage["04_production"]["total"] == 6


@pytest.mark.parametrize("runtime", ["google-adk", "langgraph"])
def test_production_stage_reliability_filter_and_jira_mcp_approval(runtime: str) -> None:
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock", enable_chaos_headers=True)))

    # 1. GDPR breach audit filters out tier-3 unverified rumor BLOG-RUMOR-999
    r1 = client.post(
        "/agent/run",
        json={
            "runtime": runtime,
            "stage": "04_production",
            "message": "Audit SOP-INC-006 against GDPR breach notification requirements and check any live regulatory advisories.",
        },
    )
    ev1 = dict(_parse_sse(r1.text))
    assert "BLOG-RUMOR-999" in ev1["sources"]["filtered_unverified_ids"]
    assert "BLOG-RUMOR-999" not in "".join(
        str(d.get("text", "")) for n, d in _parse_sse(r1.text) if n == "token"
    )
    assert any(c["doc_id"] == "EDPB-2026-11-04" for c in ev1["sources"]["citations"])

    # 2. EU AI Act audit proposes Jira ticket -> human approves -> 409 idempotency guard
    r2 = client.post(
        "/agent/run",
        json={
            "runtime": runtime,
            "stage": "04_production",
            "message": "Audit SOP-AI-003 against EU AI Act high-risk human oversight obligations and propose a Jira remediation ticket.",
        },
    )
    ev2 = dict(_parse_sse(r2.text))
    apr = ev2["approval_required"]
    assert apr["sop_id"] == "SOP-AI-003"
    assert apr["status"] == "pending_approval"
    assert apr["jira_ticket_key"] is None

    ok = client.post(
        f"/approvals/{apr['approval_id']}",
        json={"decision": "approve", "reviewer": "ciso@enterprise.io"},
    )
    assert ok.status_code == 200
    assert ok.json()["jira_ticket_key"].startswith("SEC-2026-")
    assert (
        client.post(
            f"/approvals/{apr['approval_id']}",
            json={"decision": "approve", "reviewer": "ciso@enterprise.io"},
        ).status_code
        == 409
    )
