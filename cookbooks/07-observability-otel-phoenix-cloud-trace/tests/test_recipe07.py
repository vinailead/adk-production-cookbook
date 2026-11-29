"""Offline tests for Recipe 07 — OpenTelemetry Tracing & Feedback."""

from __future__ import annotations

import json

from adk_resilience import ResilienceSettings
from fastapi.testclient import TestClient
from r07_observability.main import create_app


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    cur = ""
    for line in raw.splitlines():
        if line.startswith("event: "):
            cur = line.removeprefix("event: ").strip()
        elif line.startswith("data: "):
            events.append((cur, json.loads(line.removeprefix("data: ").strip())))
    return events


def test_trace_tree_failover_span_redaction_and_feedback() -> None:
    client = TestClient(create_app(ResilienceSettings(provider_mode="mock", enable_chaos_headers=True)))
    assert client.get("/").status_code == 200

    secret = "AIzaSyTraceLeakTestSecret123456789012"
    res = client.post(
        "/agent/run",
        headers={"X-Simulate-Provider-Failure": "gemini"},
        json={"message": f"Check Pro seat overages (do not leak {secret}) " + "x" * 160},
    )
    assert res.status_code == 200
    done = dict(_parse_sse(res.text))["done"]
    trace_id = done["trace_id"]
    assert len(trace_id) == 32

    trace = client.get(f"/traces/{trace_id}").json()
    span_names = {s["name"] for s in trace["spans"]}
    assert "agent.run" in span_names
    assert "tool.search_cloudpulse_kb" in span_names
    assert "llm.provider_failover" in span_names

    # Verify secret and long text were redacted in spans
    serialized = json.dumps(trace)
    assert secret not in serialized
    assert "[REDACTED_LEN]" in serialized

    # Attach human feedback to trace
    fb = client.post("/feedback", json={"trace_id": trace_id, "score": 1, "comment": "Accurate overage citation"})
    assert fb.status_code == 200
    assert len(client.get(f"/traces/{trace_id}").json()["feedback"]) == 1
