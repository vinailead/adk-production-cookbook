# System Architecture & ADLC Design

## 1. Core Architectural Principle
Every recipe separates **agent capability** from **production infrastructure**.

- `packages/adk-resilience` owns the reusable runtime spine: `ResilientLlm`, `BudgetGuard`, chaos fault injection, `structlog` JSON logging, Prometheus metrics, rate limiting, security headers, PII redaction, recursive output sanitization, and typed SSE framing.
- Each recipe under `cookbooks/<NN>-<slug>/` owns exactly **one new agentic capability** (e.g., compiled hybrid RAG in 02, live status + web grounding in 03) without re-implementing transport or hardening boilerplate.

## 2. Multi-Provider Failover Flow

```mermaid
sequenceDiagram
    participant UI as /play Console
    participant API as FastAPI Recipe Service
    participant ADK as Google ADK Runner
    participant Router as ResilientLlm (BaseLlm)
    participant P1 as Gemini (Primary)
    participant P2 as Claude / OpenAI (LiteLlm)

    UI->>API: POST /agent/run (optional X-Simulate-Provider-Failure: gemini)
    API->>API: Sanitize input + Rate Limit + BudgetGuard init
    API->>ADK: run_async(user_id, session_id, message)
    ADK->>Router: generate_content_async(llm_request)
    Router->>P1: Attempt primary model
    P1-->>Router: 429 / 503 / timeout (retriable)
    Router->>Router: Record failure + open circuit if threshold hit
    Router-->>UI: SSE event: provider_failover (gemini -> claude)
    Router->>P2: Fail over via LiteLlm
    P2-->>Router: Stream tokens / tool call
    Router->>Router: BudgetGuard.record_usage()
    Router-->>UI: SSE events: token, budget, done
```

## 3. Shared HTTP & SSE Contract
Every recipe exposes the same operational contract so the `/play` diagnostics console works uniformly across the entire catalog:

- `POST /agent/run` → `text/event-stream` with typed JSON payloads:
  - `event: status` — lifecycle phases (`accepted`, `retrieving`, `grounding`, `generating`)
  - `event: provider_failover` — explicit failover trace (`from_provider`, `to_provider`, `reason`, `attempt`)
  - `event: sources` — typed citations (`doc_id`, `section`, `effective_date`, `quote`, `origin`)
  - `event: token` — incremental output chunks
  - `event: budget` — estimated token & USD spend summary for the request
  - `event: done` — final response envelope (`provider_used`, `failover_occurred`, `grounding_mode`, `request_id`)
  - `event: error` — privacy-safe error payload (no stack traces or credentials)
- `GET /healthz` — liveness probe
- `GET /readyz` — readiness probe (verifies configured providers & local indices)
- `GET /providers` — live circuit-breaker state per provider tier
- `GET /metrics` — Prometheus scrape endpoint

## 4. ADLC Governance Layers
1. **Spec & Schema Validation:** `schemas/recipe.schema.json` enforces required metadata, starter prompts, port uniqueness, and phase status.
2. **ADRs:** Architectural decisions live alongside code in `docs/adr/`.
3. **Deterministic Verification:** All tests run offline with $0 API spend, testing failover, budget exhaustion, error privacy, and unsupported-claim refusals.
4. **Least-Privilege CI:** GitHub Actions runs with `permissions: contents: read` and dummy placeholder secrets only.
