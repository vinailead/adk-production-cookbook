# CloudPulse Ops — End-to-End Autonomous Support & Billing Command Center

> **Reference Blueprint** · Domain: **Enterprise SaaS Operations** · Port: `:8020`

This flagship reference application wires **all 10 ADK Production Cookbook pillars** into a single deployable operations backend and interactive Command Center UI:

1. **Multi-Provider Resilience:** Native Google ADK `Gemini` primary → `Claude` / `OpenAI` (`LiteLlm`) → `Ollama` / `Mock` with retriable-only failover, circuit breakers, chaos toggle, and in-loop `BudgetGuard`.
2. **Compiled Hybrid Knowledge + Live Status Grounding:** Combines `CP-SLA-001`..`CP-PLAN-006` policy artifacts with live regional incident status (`us-east-1` degraded / `eu-west-1` operational) across failover.
3. **Dual Memory Layers:** Per-thread ADK `SessionService` + tenant-isolated durable `user_id` billing preference store (`GET/POST/DELETE /memories/{user_id}`).
4. **OpenTelemetry Tracing + Human Feedback:** Root `agent.run` and child tool/failover spans with `<120`-char secret redaction (`GET /traces`, `POST /feedback`).
5. **Hard ADK Guardrail Callbacks:** Zero-token `before_model_callback` injection & off-topic blocking + `after_model_callback` redaction.
6. **Human-Approved MCP Billing Actions:** Proposal-only ADK tool (`propose_billing_action`) gated by policy `CP-REF-003`, idempotent `POST /approvals/{id}`, and immutable `GET /audit-log`.

```mermaid
flowchart TB
  UI["Next.js Command Center (:3000/blueprints/cloudpulse-ops-command-center/play)"] --> API["FastAPI Ops Gateway (:8020)"]
  API --> CB["ADK before_model_callback (Zero-Token Guardrail)"]
  CB --> ADK["Google ADK Runner + ResilientLlm (Gemini -> Claude -> OpenAI -> Ollama)"]
  ADK --> KB["Compiled KB (FTS5+Cosine)"]
  ADK --> LIVE["Live Regional Status Feed"]
  ADK --> MEM["Durable User Memory Store"]
  ADK --> MCP["Approval & Sandbox MCP Ledger (HITL Gate)"]
  API --> OTEL["OpenTelemetry Spans + Prometheus /metrics"]
```

## Run it locally ($0 API spend)

```bash
# Terminal 1: Start the unified Blueprint backend on :8020
make dev-blueprint

# Terminal 2: Launch the Next.js portal on :3000
make portal-dev
# Open http://localhost:3000/blueprints/cloudpulse-ops-command-center/play
```

## Test it

```bash
uv run pytest blueprints/cloudpulse-ops-command-center/tests -v
```
