"""Policy-gated approval workflow and sandbox MCP billing executor."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

SEEDED_INVOICES: dict[str, dict[str, Any]] = {
    "INV-2026-881": {"workspace": "acme-prod", "tier": "Pro", "amount_usd": 2000.0, "age_days": 12},
    "INV-2026-904": {"workspace": "northstar-io", "tier": "Pro", "amount_usd": 640.0, "age_days": 9},
    "INV-2026-712": {"workspace": "globex-ent", "tier": "Enterprise", "amount_usd": 8500.0, "age_days": 45},
}


@dataclass
class ApprovalRecord:
    approval_id: str
    invoice_id: str
    action_type: str
    amount_usd: float
    reason: str
    requested_by_user: str
    requires_manager_approval: bool
    policy_note: str
    status: str = "pending_approval"  # pending_approval | approved_executed | rejected
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    decided_at: str | None = None
    decided_by: str | None = None
    mcp_receipt_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "approval_id": self.approval_id,
            "invoice_id": self.invoice_id,
            "action_type": self.action_type,
            "amount_usd": round(self.amount_usd, 2),
            "reason": self.reason,
            "requested_by_user": self.requested_by_user,
            "requires_manager_approval": self.requires_manager_approval,
            "policy_note": self.policy_note,
            "status": self.status,
            "created_at": self.created_at,
            "decided_at": self.decided_at,
            "decided_by": self.decided_by,
            "mcp_receipt_id": self.mcp_receipt_id,
        }


class ApprovalAndMcpLedger:
    """Owns billing policy evaluation, HITL state machine, sandbox MCP call, and audit log."""

    def __init__(self) -> None:
        self._approvals: dict[str, ApprovalRecord] = {}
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
        invoice_id: str,
        action_type: str,
        amount_usd: float,
        reason: str,
        requested_by_user: str,
    ) -> ApprovalRecord:
        norm_inv = invoice_id.strip().upper()
        invoice = SEEDED_INVOICES.get(norm_inv)
        capped_amount = max(1.0, round(float(amount_usd), 2))
        if invoice and capped_amount > invoice["amount_usd"]:
            capped_amount = float(invoice["amount_usd"])

        requires_manager = capped_amount > 250.0 or (invoice is not None and invoice["age_days"] > 30)
        policy_note = (
            "CP-REF-003: Amount exceeds $250 or invoice >30 days — explicit manager approval required before MCP execution."
            if requires_manager
            else "CP-REF-003: Within standard threshold — human operator approval still required before MCP execution."
        )

        rec = ApprovalRecord(
            approval_id=f"apr_{uuid.uuid4().hex[:10]}",
            invoice_id=norm_inv,
            action_type=action_type if action_type in {"sla_credit", "refund"} else "sla_credit",
            amount_usd=capped_amount,
            reason=reason[:240],
            requested_by_user=requested_by_user,
            requires_manager_approval=requires_manager,
            policy_note=policy_note,
        )
        self._approvals[rec.approval_id] = rec
        self._log("action_proposed", rec.to_dict())
        return rec

    def decide(self, *, approval_id: str, decision: str, reviewer: str) -> ApprovalRecord:
        rec = self._approvals.get(approval_id)
        if rec is None:
            raise KeyError(f"Approval {approval_id} not found")
        if rec.status != "pending_approval":
            raise ValueError(f"Approval {approval_id} already finalized with status={rec.status}")

        rec.decided_at = datetime.now(UTC).isoformat()
        rec.decided_by = reviewer

        if decision == "approve":
            # Execute sandbox MCP billing tool ONLY after explicit human authorization
            rec.mcp_receipt_id = f"mcp_sandbox_{rec.action_type}_{uuid.uuid4().hex[:8]}"
            rec.status = "approved_executed"
            self._log(
                "mcp_action_executed",
                {
                    "approval_id": rec.approval_id,
                    "invoice_id": rec.invoice_id,
                    "amount_usd": rec.amount_usd,
                    "reviewer": reviewer,
                    "mcp_receipt_id": rec.mcp_receipt_id,
                    "mcp_server": "stripe-billing-sandbox",
                },
            )
        elif decision == "reject":
            rec.status = "rejected"
            self._log(
                "action_rejected",
                {"approval_id": rec.approval_id, "reviewer": reviewer},
            )
        else:
            raise ValueError("Decision must be 'approve' or 'reject'.")
        return rec

    def list_approvals(self) -> list[dict[str, Any]]:
        return [r.to_dict() for r in reversed(list(self._approvals.values()))]

    def list_audit_log(self) -> list[dict[str, Any]]:
        return list(reversed(self._audit_log))
