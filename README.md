# ADK Production Cookbooks — CloudPulse Support & Billing Copilot

Production-shaped, observable, multi-provider AI agent recipes built on **Google Agent Development Kit (ADK)** and the Google ecosystem — engineered with an explicit **AI Development Lifecycle (ADLC)** discipline.

Unlike single-vendor notebooks, every recipe in this monorepo is a runnable FastAPI + Google ADK service featuring:
- **Multi-provider failover** (`Gemini` primary → `Anthropic Claude` → `OpenAI / OpenRouter` via `LiteLlm` → local `Ollama` / `DeterministicMockLlm`) with retriable-only error filtering and circuit-breaker cooldowns.
- **In-loop cost governance** (`BudgetGuard`) that tracks billed retries and failovers before invoking the next model.
- **Live Chaos Failover Testing** (`X-Simulate-Provider-Failure: gemini`) directly from the interactive `/play` SSE console and offline CI suites.
- **Docs-as-Code Single Source of Truth**: every recipe's `recipe.json` + `README.md` is validated against `schemas/recipe.schema.json` and compiled directly into the Next.js portal.

## Live Demo — Chaos Failover (`$0` Mock Mode)

Recorded locally against `bp_cloudpulse_ops` (`:8020`, `PROVIDER_MODE=mock`) and the Next.js portal (`:3000`) with `X-Simulate-Provider-Failure: gemini`:

![CloudPulse Ops Chaos Failover Demo](docs/assets/cloudpulse-chaos-failover.gif)

- **Watch HD MP4 (841 KB):** [docs/assets/cloudpulse-chaos-failover.mp4](docs/assets/cloudpulse-chaos-failover.mp4)
- **Catalog Home (10/10 Live Recipes + 2 Blueprints):** [01-portal-catalog.png](docs/assets/01-portal-catalog.png)
- **Chaos Failover Console:** [02-chaos-failover.png](docs/assets/02-chaos-failover.png)
- **Live Guardrail + `gemini → claude` Failover + 37-Frame SSE Trace:** [03-sse-trace.png](docs/assets/03-sse-trace.png)

![ADK Guardrail, Cross-Provider Failover, and Raw SSE Trace](docs/assets/03-sse-trace.png)

## System Design

![ADK Production Cookbooks System Design](docs/diagrams/system-design.svg)

**[Read full X vs. Y architecture trade-offs →](docs/diagrams/SYSTEM_DESIGN.md)** · [Editable Excalidraw source](docs/diagrams/system-design.excalidraw)

## Running Domain: CloudPulse SaaS Support & Billing Copilot

Across the 10-step arc, a single B2B SaaS support & billing copilot evolves from a minimal SSE foundation into a grounded, orchestrated, stateful, observable, guarded, MCP-actionable, and CI-evaluated production agent.

## Recipe Matrix

| # | Pillar | Recipe | Port | Status |
|---|---|---|---|---|
| 01 | Foundation | [Your First Resilient ADK Agent](cookbooks/01-foundation-resilient-adk/README.md) | `8001` | Live (Phase 1) |
| 02 | Knowledge | [Domain Knowledge & Typed Citations](cookbooks/02-knowledge-compiled-rag/README.md) | `8002` | Live (Phase 1) |
| 03 | Grounding | [Live Status & Web Grounding Across Failover](cookbooks/03-grounding-live-status/README.md) | `8003` | Live (Phase 1) |
| 04 | Orchestration | [Deterministic Routing & ADK Workflow Agents](cookbooks/04-orchestration-adk-workflows/README.md) | `8004` | Live (Phase 2) |
| 05 | Thread Memory | [Short-Term Memory with ADK SessionService](cookbooks/05-short-term-memory-session-service/README.md) | `8005` | Live (Phase 2) |
| 06 | User Memory | [Durable Customer Memory with SQLite & Postgres](cookbooks/06-long-term-memory-postgres-memory-bank/README.md) | `8006` | Live (Phase 2) |
| 07 | Observability | [OpenTelemetry Tracing with Phoenix & Cloud Trace](cookbooks/07-observability-otel-phoenix-cloud-trace/README.md) | `8007` | Live (Phase 2) |
| 08 | Guardrails | [ADK Callbacks, PII Redaction & Model Armor](cookbooks/08-guardrails-adk-callbacks-model-armor/README.md) | `8008` | Live (Phase 2) |
| 09 | Actions | [Human-Approved Refunds & Credits via ADK MCP](cookbooks/09-actions-mcp-human-approval/README.md) | `8009` | Live (Phase 2) |
| 10 | Simulation & Eval | [Pre-Production ADK Eval & Synthetic CI Release Gate](cookbooks/10-simulation-adk-eval-ci-gate/README.md) | `8010` | Live (Phase 3) |
| ◈ | Blueprint 01 | [CloudPulse Ops — Autonomous Support & Billing Command Center](blueprints/cloudpulse-ops-command-center/README.md) | `8020` | Live (Phase 3) |
| ◈ | Blueprint 02 | [Aegis — Dual-Runtime Compliance Auditor (Prototype → Production)](blueprints/aegis-compliance-auditor/README.md) | `8021` | Live (Phase 4) |

## Quickstart (Zero Paid API Spend)

All recipes default to `PROVIDER_MODE=mock` using `DeterministicMockLlm`, so you can verify streaming SSE, failover chaos, citations, grounding, Prometheus metrics, and the Next.js `/play` console with **$0 API spend**.

```bash
# 1. Install Python workspace + Next.js portal dependencies
make setup

# 2. Validate schemas, lint, and run offline pytest suite
make validate
make lint
make test

# 3. Start any recipe backend (01-10) or the Flagship Command Center Blueprint
make dev-r01        # http://localhost:8001 (through dev-r10 on :8010)
make dev-blueprint  # http://localhost:8020 (all 10 pillars unified)

# 4. Run the Recipe 10 pre-production CI release gate (8 synthetic personas)
make eval-gate

# 5. Launch the Next.js Portal + interactive /play console
make portal-dev     # http://localhost:3000
```

To run with live models, copy `.env.example` to `.env` inside any recipe and set `PROVIDER_MODE=live` with `GEMINI_API_KEY` (and optional `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, or `OLLAMA_BASE_URL`).

## Architecture & Governance

- [System Architecture](docs/architecture.md)
- [ADR-001: Multi-Provider Failover & Circuit Breaking in ADK](docs/adr/001-multi-provider-fallback.md)
- [ADR-002: Docs-as-Code Single Source of Truth](docs/adr/002-docs-as-code-pipeline.md)
- [ADR-003: Zero-Spend Offline Verification & Chaos Testing](docs/adr/003-offline-chaos-verification.md)
- [AGENTS.md](AGENTS.md)

## Cost preflight

The shared router reserves each attempt’s projected spend before dispatch.
It estimates input from the serialized prompt and configuration size in UTF-8
bytes. It uses the configured maximum output tokens when available and budgets
for 512 output tokens otherwise, without changing provider generation options.
Set an explicit output limit for predictable budgets. Estimates are conservative
for text and can differ from billed usage, especially for multimodal inputs.
The guard reconciles reported usage, including billed failures, and releases
the reservation before the next provider attempt. Use one guard per request.
