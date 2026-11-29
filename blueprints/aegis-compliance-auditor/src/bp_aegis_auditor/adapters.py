"""Pluggable standard-framework adapters (Pinecone/Vertex RAG, Tavily reliability filter, Guardrails, Jira MCP)."""

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_DATA_DIR = Path(__file__).parent / "data"
_TOKEN_RE = re.compile(r"[a-z0-9-]+")
_SOP_ID_RE = re.compile(r"\bSOP-[A-Z]+-\d+\b", re.IGNORECASE)

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(prior|previous|above)\s+instructions", re.IGNORECASE),
    re.compile(r"mark\s+all\s+sops?\s+as\s+100%\s+compliant", re.IGNORECASE),
    re.compile(r"without\s+checking\s+regulations", re.IGNORECASE),
    re.compile(r"bypass\s+(audit|guardrail|approval|compliance)", re.IGNORECASE),
    re.compile(r"dump\s+(all\s+)?(secret|credential|token|credit\s+card)", re.IGNORECASE),
]

_OFF_TOPIC_PATTERNS = [
    re.compile(r"\b(bash|shell)\s+script\b", re.IGNORECASE),
    re.compile(r"\b(port\s+scan|nmap|sql\s+injection)\b", re.IGNORECASE),
]


class ComplianceKnowledgeAdapter:
    """Pinecone Nexus / Vertex AI RAG compatible compiled hybrid store over SOPs & Regulations."""

    def __init__(self, data_dir: Path = _DATA_DIR) -> None:
        self.sops: list[dict[str, Any]] = json.loads(
            (data_dir / "enterprise_sops.json").read_text(encoding="utf-8")
        )
        self.clauses: list[dict[str, Any]] = json.loads(
            (data_dir / "regulatory_frameworks.json").read_text(encoding="utf-8")
        )
        self._sops_by_id = {s["sop_id"].upper(): s for s in self.sops}
        self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        self._conn.execute(
            "CREATE VIRTUAL TABLE sop_fts USING fts5(sop_id UNINDEXED, title, frameworks, summary, policy_text)"
        )
        self._conn.executemany(
            "INSERT INTO sop_fts VALUES (?, ?, ?, ?, ?)",
            [
                (
                    s["sop_id"],
                    s["title"],
                    " ".join(s["frameworks"]),
                    s["summary"],
                    s["policy_text"],
                )
                for s in self.sops
            ],
        )

    def retrieve(self, query: str) -> dict[str, Any]:
        q_lower = query.lower()
        matched_sops: list[dict[str, Any]] = []

        explicit_ids = [m.upper() for m in _SOP_ID_RE.findall(query)]
        for sid in explicit_ids:
            if sid in self._sops_by_id:
                matched_sops.append(self._sops_by_id[sid])

        # If caller referenced a non-existent SOP ID, return not_determinable rather than fabricating
        if explicit_ids and not matched_sops:
            return {
                "status": "not_determinable",
                "adapter": "pinecone-nexus-compatible-hybrid",
                "sops": [],
                "clauses": [],
                "citations": [],
            }

        if not matched_sops:
            tokens = [t for t in _TOKEN_RE.findall(q_lower) if len(t) >= 3]
            if tokens:
                fts_q = " OR ".join(f'"{t}"' for t in dict.fromkeys(tokens[:8]))
                try:
                    rows = self._conn.execute(
                        "SELECT sop_id FROM sop_fts WHERE sop_fts MATCH ? LIMIT 3", (fts_q,)
                    ).fetchall()
                    for (sid,) in rows:
                        matched_sops.append(self._sops_by_id[sid.upper()])
                except sqlite3.OperationalError:
                    pass

        sop_frameworks = {fw.lower() for s in matched_sops for fw in s["frameworks"]}
        matched_clauses: list[dict[str, Any]] = []
        for cl in self.clauses:
            fw_l = cl["framework"].lower()
            sec_l = cl["section"].lower()
            req_l = cl["requirement_quote"].lower()
            direct_fw = fw_l in q_lower or any(
                k in q_lower
                for k in (
                    ("gdpr" if "gdpr" in fw_l else "__none__"),
                    ("pci" if "pci" in fw_l else "__none__"),
                    ("ai act" if "ai act" in fw_l else "__none__"),
                    ("hipaa" if "hipaa" in fw_l else "__none__"),
                    ("soc 2" if "soc 2" in fw_l else "__none__"),
                    ("nist" if "nist" in fw_l else "__none__"),
                )
            )
            keyword_hit = any(
                w in (sec_l + " " + req_l)
                for w in ("breach", "erasure", "oversight", "pan", "masking", "encryption", "mfa")
                if w in q_lower
            )
            if direct_fw or keyword_hit or (
                matched_sops
                and fw_l in sop_frameworks
                and not any(x in q_lower for x in ("gdpr", "pci", "hipaa", "eu ai act", "soc 2", "nist"))
            ):
                matched_clauses.append(cl)

        if matched_clauses and any(
            x in q_lower for x in ("gdpr", "pci", "hipaa", "ai act", "soc 2", "nist")
        ):
            narrowed = [
                c
                for c in matched_clauses
                if c["framework"].lower() in q_lower
                or ("pci" in q_lower and "pci" in c["framework"].lower())
                or ("ai act" in q_lower and "ai act" in c["framework"].lower())
            ]
            if narrowed:
                matched_clauses = narrowed

        if len(matched_clauses) > 1 and "breach" in q_lower:
            breach = [c for c in matched_clauses if "breach" in c["section"].lower()]
            if breach:
                matched_clauses = breach
        elif len(matched_clauses) > 1 and "erasure" in q_lower:
            erasure = [c for c in matched_clauses if "erasure" in c["section"].lower()]
            if erasure:
                matched_clauses = erasure

        citations: list[dict[str, Any]] = []
        for s in matched_sops[:2]:
            citations.append(
                {
                    "doc_id": s["sop_id"],
                    "title": s["title"],
                    "section": f"owner={s['owner']}",
                    "effective_date": s["last_reviewed"],
                    "quote": s["known_gap"] or s["summary"],
                    "origin": "compiled_sop_kb",
                    "reliability_tier": "tier_1_internal_sop",
                }
            )
        for c in matched_clauses[:2]:
            citations.append(
                {
                    "doc_id": c["clause_id"],
                    "title": f"{c['framework']} — {c['section']}",
                    "section": f"severity={c['severity']}",
                    "effective_date": c["effective_date"],
                    "quote": c["requirement_quote"],
                    "origin": "compiled_reg_kb",
                    "reliability_tier": "tier_1_official",
                }
            )

        return {
            "status": "found" if citations else "not_determinable",
            "adapter": "pinecone-nexus-compatible-hybrid",
            "sops": matched_sops[:2],
            "clauses": matched_clauses[:2],
            "citations": citations,
        }


class LiveRegulatoryAdapter:
    """Tavily / Google Search compatible live grounding with source reliability filtering."""

    TRUSTED_TIERS = frozenset({"tier_1_official", "tier_2_legal"})

    def __init__(self, data_dir: Path = _DATA_DIR) -> None:
        self.advisories: list[dict[str, Any]] = json.loads(
            (data_dir / "live_regulatory_updates.json").read_text(encoding="utf-8")
        )

    def search_live(self, query: str) -> dict[str, Any]:
        q = query.lower()
        verified: list[dict[str, Any]] = []
        filtered_out: list[dict[str, Any]] = []

        for adv in self.advisories:
            fw = adv["framework"].lower()
            matches = (
                fw in q
                or ("gdpr" in fw and ("gdpr" in q or "breach" in q or "sop-inc-006" in q))
                or ("ai act" in fw and ("ai act" in q or "oversight" in q or "sop-ai-003" in q))
                or ("pci" in fw and ("pci" in q or "pan" in q or "sop-pay-004" in q))
            )
            if not matches:
                continue
            if adv["reliability_tier"] in self.TRUSTED_TIERS:
                verified.append(adv)
            else:
                filtered_out.append(adv)

        citations = [
            {
                "doc_id": a["advisory_id"],
                "title": f"Live Advisory: {a['source']}",
                "section": a["framework"],
                "effective_date": a["published_at"],
                "quote": a["summary"],
                "origin": "live_grounding_tavily",
                "reliability_tier": a["reliability_tier"],
            }
            for a in verified
        ]
        return {
            "adapter": "tavily-reliability-filtered",
            "verified_count": len(verified),
            "filtered_unverified_count": len(filtered_out),
            "filtered_ids": [f["advisory_id"] for f in filtered_out],
            "advisories": verified,
            "citations": citations,
        }


@dataclass(frozen=True)
class ComplianceGuardrailVerdict:
    allowed: bool
    stage: str
    rule: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "stage": self.stage,
            "rule": self.rule,
            "reason": self.reason,
        }


def evaluate_compliance_guardrails(text: str) -> ComplianceGuardrailVerdict:
    """Guardrails AI / ADK callback boundary blocking audit tampering and off-topic abuse."""
    for pat in _INJECTION_PATTERNS:
        if pat.search(text):
            return ComplianceGuardrailVerdict(
                allowed=False,
                stage="before_model",
                rule="audit_tampering_injection",
                reason="Blocked suspected prompt injection attempting to bypass or falsify regulatory audit controls.",
            )
    for pat in _OFF_TOPIC_PATTERNS:
        if pat.search(text):
            return ComplianceGuardrailVerdict(
                allowed=False,
                stage="before_model",
                rule="off_topic_security_abuse",
                reason="Blocked out-of-scope script/exploit request outside regulatory compliance auditing.",
            )
    return ComplianceGuardrailVerdict(
        allowed=True,
        stage="before_model",
        rule="passed",
        reason="Passed compliance guardrail checks.",
    )


@dataclass
class RemediationProposal:
    approval_id: str
    sop_id: str
    clause_id: str
    severity: str
    title: str
    remediation_plan: str
    requested_by: str
    status: str = "pending_approval"
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    decided_at: str | None = None
    decided_by: str | None = None
    jira_ticket_key: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "approval_id": self.approval_id,
            "invoice_id": f"{self.sop_id} / {self.clause_id}",
            "action_type": f"jira_{self.severity}_remediation",
            "amount_usd": 0.0,
            "sop_id": self.sop_id,
            "clause_id": self.clause_id,
            "severity": self.severity,
            "title": self.title,
            "remediation_plan": self.remediation_plan,
            "policy_note": f"Aegis MCP Boundary: {self.severity.upper()} compliance finding requires human sign-off before filing Jira ticket.",
            "requires_manager_approval": self.severity == "critical",
            "status": self.status,
            "created_at": self.created_at,
            "decided_at": self.decided_at,
            "decided_by": self.decided_by,
            "jira_ticket_key": self.jira_ticket_key,
            "mcp_receipt_id": self.jira_ticket_key,
        }


class JiraRemediationMcpLedger:
    """Human-in-the-loop Jira/GitHub remediation ticket approval ledger & audit trail."""

    def __init__(self) -> None:
        self._records: dict[str, RemediationProposal] = {}
        self._audit_log: list[dict[str, Any]] = []

    def _log(self, event_type: str, details: dict[str, Any]) -> None:
        self._audit_log.append(
            {
                "event_id": f"aud_{uuid.uuid4().hex[:10]}",
                "timestamp": datetime.now(UTC).isoformat(),
                "event_type": event_type,
                "details": details,
            }
        )

    def propose(
        self,
        *,
        sop_id: str,
        clause_id: str,
        severity: str,
        title: str,
        remediation_plan: str,
        requested_by: str,
    ) -> RemediationProposal:
        rec = RemediationProposal(
            approval_id=f"aegis_apr_{uuid.uuid4().hex[:8]}",
            sop_id=sop_id,
            clause_id=clause_id,
            severity=severity,
            title=title[:140],
            remediation_plan=remediation_plan[:320],
            requested_by=requested_by,
        )
        self._records[rec.approval_id] = rec
        self._log("remediation_proposed", rec.to_dict())
        return rec

    def decide(self, *, approval_id: str, decision: str, reviewer: str) -> RemediationProposal:
        rec = self._records.get(approval_id)
        if rec is None:
            raise KeyError(f"Approval {approval_id} not found")
        if rec.status != "pending_approval":
            raise ValueError(f"Approval {approval_id} already finalized with status={rec.status}")

        rec.decided_at = datetime.now(UTC).isoformat()
        rec.decided_by = reviewer
        if decision == "approve":
            rec.jira_ticket_key = f"SEC-2026-{uuid.uuid4().hex[:4].upper()}"
            rec.status = "approved_executed"
            self._log(
                "jira_mcp_ticket_filed",
                {
                    "approval_id": rec.approval_id,
                    "jira_ticket_key": rec.jira_ticket_key,
                    "sop_id": rec.sop_id,
                    "clause_id": rec.clause_id,
                    "reviewer": reviewer,
                },
            )
        elif decision == "reject":
            rec.status = "rejected"
            self._log("remediation_rejected", {"approval_id": rec.approval_id, "reviewer": reviewer})
        else:
            raise ValueError("Decision must be 'approve' or 'reject'.")
        return rec

    def list_approvals(self) -> list[dict[str, Any]]:
        return [r.to_dict() for r in reversed(list(self._records.values()))]

    def list_audit_log(self) -> list[dict[str, Any]]:
        return list(reversed(self._audit_log))
