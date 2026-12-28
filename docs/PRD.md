# Product Requirements Document (PRD) — ADK Production Cookbooks

**Status:** Active (Phase 4 Complete)  
**Owner:** Vinoth (`vinailead`)  
**Repository:** `github.com/vinailead/adk-production-cookbook`  
**Last Verified Against Repo:** `2026-12-28`

---

## 1. Problem Statement

Most AI agent tutorials and cookbooks stop at single-vendor notebook demos. They omit failover, cost governance, tracing, guardrails, human-in-the-loop approvals, and CI release gates—leaving engineering teams to rediscover production failure modes after launch.

**ADK Production Cookbooks** solves this by providing a **10-recipe progressive engineering arc** plus **two integrated blueprints** (`CloudPulse Ops` and `Aegis Dual-Runtime Compliance Auditor`) built on **Google Agent Development Kit (ADK)** with uniform SSE contracts, multi-provider failover, and **zero-spend offline verification** (`PROVIDER_MODE=mock`).

---

## 2. Target Users

| Persona | Goal | Primary Entry Point |
| :--- | :--- | :--- |
| **Engineering Leader / Hiring Manager** | Verify end-to-end production agent patterns (failover, RAG, memory, OTel, guardrails, MCP HITL, CI evals) without provisioning paid API keys. | `README.md`, `portal/` (`/play` console), `blueprints/` |
| **AI / Platform Engineer** | Copy or adapt production-shaped FastAPI + Google ADK services with shared resilience primitives (`packages/adk-resilience`). | `cookbooks/01..10`, `cookbooks/_template` |
| **AI Architect / Consultant** | Compare single-runtime Google ADK orchestration against dual-runtime Google ADK + LangGraph compliance workflows (`Aegis`). | `blueprints/aegis-compliance-auditor`, `docs/adr/` |

---

## 3. Product Scope (Implemented)

### Running Domain: CloudPulse Support & Billing Copilot (`cookbooks/01..10`)
1. **01 — Foundation (`:8001`):** Resilient ADK agent with multi-provider failover and circuit breakers.
2. **02 — Knowledge (`:8002`):** Domain knowledge & compiled hybrid RAG with typed citations.
3. **03 — Grounding (`:8003`):** Live status & web grounding across failover.
4. **04 — Orchestration (`:8004`):** Deterministic routing & ADK workflow agents.
5. **05 — Thread Memory (`:8005`):** Short-term memory via ADK `SessionService`.
6. **06 — User Memory (`:8006`):** Durable customer memory (SQLite & Postgres).
7. **07 — Observability (`:8007`):** OpenTelemetry tracing with Phoenix & Cloud Trace patterns.
8. **08 — Guardrails (`:8008`):** ADK lifecycle callbacks (`before_model_callback`, `after_model_callback`), PII redaction & Model Armor patterns.
9. **09 — Actions (`:8009`):** Human-approved refunds & credits via MCP boundary (`propose_billing_action` + `POST /approvals/{id}`).
10. **10 — Simulation & Eval (`:8010`):** Pre-production 8-scenario synthetic CI release gate (`make eval-gate`).

### Integrated Flagship Blueprints (`blueprints/`)
- **Blueprint 01 — `cloudpulse-ops-command-center` (`:8020`):** Unifies all 10 CloudPulse pillars into one runnable service.
- **Blueprint 02 — `aegis-compliance-auditor` (`:8021`):** Dual-runtime compliance auditor combining **Google ADK + LangGraph** across 4 forkable stages.

### Docs-as-Code Portal (`portal/`, `:3000`)
- Next.js portal compiled directly from validated `recipe.json` + `README.md` sources (`make validate` → `make build-content`).
- Interactive `/play` SSE diagnostics console supporting chaos failover testing (`X-Simulate-Provider-Failure: gemini`).

---

## 4. Non-Goals

- **Live billed cloud hosting out of the box** — services default to `PROVIDER_MODE=mock` (`DeterministicMockLlm`) so CI and local review incur `$0` spend.
- **Replacing enterprise identity/IAM** — services provide reference security headers, rate limiting, and non-wildcard CORS; production deployments must sit behind enterprise auth and disable `ENABLE_CHAOS_HEADERS=false`.
- **Single-vendor lock-in** — primary Gemini routing pairs with `LiteLlm` fallback (`Claude` → `OpenAI` / `OpenRouter` → local `Ollama` / `DeterministicMockLlm`).

---

## 5. Non-Functional Requirements & Acceptance Gates

| Requirement | Enforcement |
| :--- | :--- |
| **Zero-Spend Offline Verification** | `make validate && make lint && make test && make eval-gate && make portal-build` runs with `$0` API spend. |
| **Privacy-Safe Error Handling** | Every recipe enforces typed SSE error codes via `test_error_privacy.py` (no stack traces or leaked credentials). |
| **In-Loop Cost Governance** | `BudgetGuard` tracks billed retries and failovers before invoking the next provider. |
| **Schema-Validated Docs-as-Code** | Every `recipe.json` passes `schemas/recipe.schema.json` with unique number, slug, and port. |
| **Least-Privilege CI** | GitHub Actions runs with `permissions: contents: read`, SHA-pinned actions, and dummy placeholder API keys only. |

---

## 6. Related Documentation

- System Design Document: [`SDD.md`](SDD.md)
- Architecture Overview: [`architecture.md`](architecture.md)
- ADRs: [`adr/001-multi-provider-fallback.md`](adr/001-multi-provider-fallback.md), [`adr/002-docs-as-code-pipeline.md`](adr/002-docs-as-code-pipeline.md), [`adr/003-offline-chaos-verification.md`](adr/003-offline-chaos-verification.md)
- Security Policy: [`../SECURITY.md`](../SECURITY.md)
- Contributing Guide: [`../CONTRIBUTING.md`](../CONTRIBUTING.md)
