# Human-Approved Refunds & Credits via ADK MCP

> **Recipe 09 of 10** · Pillar: **Actions** · Domain: **CloudPulse Support & Billing Copilot**

Recipe 08 taught the agent to refuse unsafe prompts. This recipe grants the agent its first external side effect — **issuing an SLA credit or invoice refund** — without ever giving the LLM uncontrolled financial authority.

## What you'll build
- **Proposal-only ADK tool (`propose_billing_action`)**: validates the invoice against policy `CP-REF-003` (flagging >$250 or >30-day invoices for manager approval) and creates a `pending_approval` record instead of moving money.
- **SSE `event: approval_required`**: surfaces interactive **Approve / Reject** controls directly inside `/play`.
- **Idempotent Approval State Machine (`POST /approvals/{approval_id}`)**: executes the sandbox Stripe/Billing MCP call **only** on explicit human approval and rejects double-approvals with HTTP `409 Conflict`.
- **Immutable Audit Trail (`GET /audit-log`)**: records every proposal, approval, MCP receipt ID, and rejection.

## Prerequisites
- Python 3.12+ and `uv`. Runs offline with $0 spend in `PROVIDER_MODE=mock`.

## Run it
```bash
make dev-r09   # http://localhost:8009
```

## Design decisions
- **Model proposes, FastAPI disposes:** Separating tool proposal from MCP execution prevents prompt-injected refunds even if a model is tricked.
- **Strict idempotency:** Re-submitting `POST /approvals/{id}` returns `409 Conflict` so retries can never double-refund an invoice.

## Failure modes
- **Over-refund attempt:** `ApprovalAndMcpLedger` caps proposed amounts to the verified invoice total.
- **Duplicate approval click:** Blocked with `409 Conflict` and logged cleanly.

## Test it
```bash
uv run pytest cookbooks/09-actions-mcp-human-approval/tests -v
```
