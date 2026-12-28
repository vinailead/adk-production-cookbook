# System Design Document (SDD) — ADK Production Cookbooks

**Status:** Active  
**Last Verified Against Repo:** `2026-12-28`

This SDD consolidates the technical design across the shared runtime (`packages/adk-resilience`), the 10-recipe arc (`cookbooks/01..10`), the 2 flagship blueprints (`blueprints/`), and the docs-as-code Next.js portal (`portal/`).

---

## 1. Repository & Workspace Topology

```text
adk-production-cookbooks/
├── packages/
│   └── adk-resilience/        # Shared runtime: ResilientLlm, BudgetGuard, security, SSE, metrics
├── cookbooks/
│   ├── _template/             # Canonical scaffolding template (`npm run new:cookbook`)
│   ├── 01-foundation-resilient-adk/          (:8001)
│   ├── 02-knowledge-compiled-rag/            (:8002)
│   ├── 03-grounding-live-status/             (:8003)
│   ├── 04-orchestration-adk-workflows/       (:8004)
│   ├── 05-short-term-memory-session-service/ (:8005)
│   ├── 06-long-term-memory-postgres-memory-bank/ (:8006)
│   ├── 07-observability-otel-phoenix-cloud-trace/ (:8007)
│   ├── 08-guardrails-adk-callbacks-model-armor/   (:8008)
│   ├── 09-actions-mcp-human-approval/        (:8009)
│   └── 10-simulation-adk-eval-ci-gate/       (:8010)
├── blueprints/
│   ├── cloudpulse-ops-command-center/        (:8020) — All 10 pillars unified
│   └── aegis-compliance-auditor/             (:8021) — Dual-runtime ADK + LangGraph
├── portal/                    # Next.js docs-as-code portal + interactive /play console (:3000)
├── schemas/                   # JSON Schema validating every recipe.json
├── docs/                      # PRD, SDD, architecture.md, ADR-001–003
├── docker-compose.yml         # Full 13-service stack (portal + 10 recipes + 2 blueprints)
└── Makefile                   # Unified local verification and dev entrypoints
```

---

## 2. Shared Runtime Spine (`packages/adk-resilience`)

Every service reuses one hardened core rather than duplicating boilerplate:

1. **Multi-Provider Failover (`ResilientLlm`)**
   - Primary: `Gemini` → Fallback chain via `LiteLlm`: `Anthropic Claude` → `OpenAI / OpenRouter` → local `Ollama` / `DeterministicMockLlm`.
   - Filters for retriable errors (`429`, `503`, timeout), applies circuit-breaker cooldowns, and emits explicit `provider_failover` SSE events.
2. **In-Loop Cost Governance (`BudgetGuard`)**
   - Tracks billed retries and failover attempts *before* dispatching the next model call.
   - Fails closed with privacy-safe `budget_exceeded` SSE error event when limits are reached.
3. **Security Boundary (`security.py`)**
   - Input length cap (`MAX_INPUT_CHARS = 8000`), control-char stripping, secret/PII redaction (`AIza...`, `sk-ant-...`, `sk-...`, Bearer tokens, SSNs, card numbers).
   - `sanitize_recursive()` walks nested `dict` and `list` payloads prior to SSE serialization.
   - Security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Cache-Control: no-store`), sliding-window rate limiting, and explicit CORS allowlists.
4. **Chaos Fault Injection (Dev/CI Only)**
   - Optional `X-Simulate-Provider-Failure: gemini` header gated by `ENABLE_CHAOS_HEADERS=true`.
   - **Must be set to `ENABLE_CHAOS_HEADERS=false`** in any internet-facing deployment.

---

## 3. Uniform Service API & SSE Contract

Every FastAPI service (`:8001`–`:8010`, `:8020`, `:8021`) implements:

| Endpoint | Purpose |
| :--- | :--- |
| `POST /agent/run` | `text/event-stream` emitting typed events: `status`, `provider_failover`, `sources`, `token`, `budget`, `done`, `error`. |
| `GET /healthz` | Liveness probe. |
| `GET /readyz` | Readiness probe checking configured providers and local indices. |
| `GET /providers` | Live circuit-breaker status per provider tier. |
| `GET /metrics` | Prometheus scrape endpoint. |

Recipe 09 and the CloudPulse Ops Blueprint additionally enforce the HITL financial boundary (`propose_billing_action` → `POST /approvals/{id}` with policy caps, `409 Conflict` idempotency, and audit logging).

---

## 4. Docs-as-Code Compilation Pipeline

1. Each cookbook/blueprint owns its `recipe.json` and `README.md`.
2. `make validate` (`npm run validate`) validates metadata, unique numbers/slugs/ports, and required README sections against `schemas/recipe.schema.json`.
3. `make build-content` compiles validated specs into `portal/src/generated/content.json` (never hand-edited).
4. `portal/` renders the documentation site and unified `/play` diagnostics console directly from compiled metadata.

---

## 5. Observability, Guardrails & Eval Gate

- **Recipe 07 (Observability):** OpenTelemetry span export design compatible with Phoenix & Cloud Trace; span attributes redacted and truncated to `<= 120` chars.
- **Recipe 08 (Guardrails):** `before_model_callback` blocks prompt injection / unsafe requests at **0 LLM attempts**; `after_model_callback` scrubs secrets before output.
- **Recipe 10 (CI Release Gate):** `make eval-gate` executes 8 synthetic persona scenarios under `PROVIDER_MODE=mock` with `--min-pass-rate 1.0`.

---

## 6. Deployment & Operations

- **Local dev:** `make setup`, then `make dev-r01`..`dev-r10`, `make dev-blueprint` (`:8020`), `make dev-aegis` (`:8021`), and `make portal-dev` (`:3000`).
- **Containers:** `docker compose up --build` starts all 10 recipes, 2 blueprints, and the Next.js portal.
- **Environment:** Copy [`.env.example`](../.env.example) to `.env` for live provider testing; keep `PROVIDER_MODE=mock` for offline verification.
