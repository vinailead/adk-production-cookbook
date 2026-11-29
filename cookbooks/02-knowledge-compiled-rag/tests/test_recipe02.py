"""Offline tests for Recipe 02 — Compiled Domain Knowledge & Typed Citations."""

from __future__ import annotations

import json

from adk_resilience import ResilienceSettings
from fastapi.testclient import TestClient
from r02_knowledge.main import create_app


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    cur_event = ""
    for line in raw.splitlines():
        if line.startswith("event: "):
            cur_event = line.removeprefix("event: ").strip()
        elif line.startswith("data: "):
            events.append((cur_event, json.loads(line.removeprefix("data: ").strip())))
    return events


def test_readyz_and_knowledge_docs_endpoint() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock"))
    client = TestClient(app)

    r_root = client.get("/")
    assert r_root.status_code == 200
    assert r_root.json()["recipe"] == "02-knowledge-compiled-rag"

    ready = client.get("/readyz").json()
    assert ready["status"] == "ready"
    assert ready["indexed_documents"] == 6

    docs = client.get("/knowledge/docs").json()["documents"]
    doc_ids = {d["doc_id"] for d in docs}
    assert "CP-SLA-001" in doc_ids
    assert "CP-REF-003" in doc_ids


def test_supported_policy_question_emits_typed_citations() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock"))
    client = TestClient(app)

    res = client.post(
        "/agent/run",
        json={"message": "What SLA credit percentage applies if Pro uptime drops below 99.5%?"},
    )
    assert res.status_code == 200
    events = _parse_sse(res.text)
    sources = [data for name, data in events if name == "sources"]
    assert len(sources) == 1
    assert sources[0]["grounding_status"] == "grounded"
    doc_ids = [c["doc_id"] for c in sources[0]["citations"]]
    assert "CP-SLA-001" in doc_ids
    assert sources[0]["citations"][0]["effective_date"] == "2026-01-15"

    done = dict(events)["done"]
    assert done["grounding_status"] == "grounded"
    assert done["citation_count"] >= 1


def test_unsupported_question_returns_not_determinable() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock"))
    client = TestClient(app)

    res = client.post(
        "/agent/run",
        json={"message": "What is the secret French recipe for chocolate souffle?"},
    )
    assert res.status_code == 200
    events = _parse_sse(res.text)
    sources = [data for name, data in events if name == "sources"]
    assert sources[0]["grounding_status"] == "not_determinable"
    assert sources[0]["citations"] == []

    done = dict(events)["done"]
    assert done["grounding_status"] == "not_determinable"
    assert "not_determinable" in res.text


def test_hipaa_baa_question_cites_security_policy() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock"))
    client = TestClient(app)

    res = client.post(
        "/agent/run",
        json={"message": "Does CloudPulse support HIPAA BAA on Starter tier?"},
    )
    assert res.status_code == 200
    events = _parse_sse(res.text)
    sources = [data for name, data in events if name == "sources"][0]
    assert sources["grounding_status"] == "grounded"
    assert any(c["doc_id"] == "CP-SEC-005" for c in sources["citations"])


def test_failover_preserves_kb_citations() -> None:
    app = create_app(ResilienceSettings(provider_mode="mock", enable_chaos_headers=True))
    client = TestClient(app)

    res = client.post(
        "/agent/run",
        headers={"X-Simulate-Provider-Failure": "gemini"},
        json={"message": "How are seat overages billed on Pro vs Enterprise plans?"},
    )
    assert res.status_code == 200
    events = _parse_sse(res.text)
    done = dict(events)["done"]
    assert done["provider_used"] == "claude"
    assert done["failover_occurred"] is True
    assert done["grounding_status"] == "grounded"
