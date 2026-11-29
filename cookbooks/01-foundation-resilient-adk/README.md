# Your First Resilient ADK Agent

> **Recipe 01 of 10** · Pillar: **Foundation** · Domain: **CloudPulse Support & Billing Copilot**

You called Gemini from a Python script and it worked. Now what happens at 2 AM when Gemini returns `429 Resource Exhausted`, a caller sends a secret API key in a prompt, or ops asks for Prometheus latency histograms?

This recipe establishes the production boundary for every cookbook that follows: **Google ADK (`LlmAgent` + `Runner`)**, **multi-provider failover (`Gemini` → `Claude` → `OpenAI` → `Ollama/Mock`)**, **typed Server-Sent Events (SSE)**, **in-loop budget enforcement**, **structured logging**, and **zero-spend offline testing**.

## What you'll build

A FastAPI service (`port 8001`) that exposes:

- `POST /agent/run` — streams typed SSE frames (`status`, `provider_failover`, `token`, `budget`, `done`, `error`).
- `GET /healthz` & `GET /readyz` — liveness and provider-aware readiness probes.
- `GET /providers` — live circuit-breaker state for every configured model tier.
- `GET /metrics` — Prometheus counters & histograms (`adk_http_requests_total`, `adk_provider_failovers_total`, `adk_budget_spend_usd_total`).
- **Live Chaos Toggle** — pass `X-Simulate-Provider-Failure: gemini` to deterministically prove live cross-provider failover without waiting for a real outage.

```mermaid
flowchart LR
  Client["Client / /play Console"] -->|"POST /agent/run (SSE)"| API["FastAPI Hardened Boundary"]
  API -->|"Sanitize + Rate Limit + BudgetGuard"| ADK["Google ADK Runner + LlmAgent"]
  ADK --> Router["ResilientLlm (ADK BaseLlm)"]
  Router -->|"Tier 0 (Primary)"| G["Gemini 2.5 Flash"]
  Router -->|"429 / 5xx / timeout"| C["Claude via LiteLlm"]
  Router -->|"Fallback / Offline"| O["OpenAI / Ollama / Mock"]
```

## Prerequisites

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- **No paid API keys required** for default `PROVIDER_MODE=mock`.
- Optional live keys: `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, or a local `OLLAMA_BASE_URL`.

## Run it

From the repository root:

```bash
# Install workspace dependencies
make setup

# Run Recipe 01 locally in zero-spend mock mode
make dev-r01
```

Stream a normal response (served by primary `gemini`):

```bash
curl -N -X POST http://localhost:8001/agent/run \
  -H "Content-Type: application/json" \
  -d '{"message":"How does CloudPulse handle SLA uptime credits across tiers?"}'
```

Simulate a Gemini 503 outage and watch live failover to `claude`:

```bash
curl -N -X POST http://localhost:8001/agent/run \
  -H "Content-Type: application/json" \
  -H "X-Simulate-Provider-Failure: gemini" \
  -d '{"message":"How does multi-provider failover work during a Gemini outage?"}'
```

Inspect live circuit-breaker state and Prometheus metrics:

```bash
curl http://localhost:8001/providers
curl http://localhost:8001/metrics | grep adk_provider_failovers_total
```

## Walk-through

### 1. Shared Resilience Spine (`packages/adk-resilience`)
Instead of duplicating retry loops across 10 recipes, `ResilientLlm` subclasses Google ADK's `BaseLlm` (`google.adk.models.base_llm.BaseLlm`). Every ADK `LlmAgent` talks to `ResilientLlm` as if it were a single model.

### 2. Concurrency-Safe Request Context (`RunContextScope`)
FastAPI serves concurrent SSE streams inside one event loop. Per-request `BudgetGuard` state and `on_failover` callbacks live in Python `ContextVar` scopes (`RequestRunContext`), never on shared singleton attributes.

### 3. Typed SSE Framing
Every SSE event passes through `sanitize_recursive()` before serialization so accidental API keys, bearer tokens, or control characters are scrubbed even inside nested JSON payloads.

## Design decisions

- **Retriable-only failover:** Failover triggers strictly on `408/429/500/502/503/504`, timeouts, or empty streams. A `400` bad-request/schema error raises `NonRetriableProviderError` immediately instead of burning quota across 3 providers.
- **In-loop budget enforcement:** `BudgetGuard.check_before_call()` and `record_usage()` execute inside the attempt loop — including billed failed attempts — so runaway retry cascades cannot breach spend caps.
- **Strict CORS allowlist:** Wildcard `*` CORS origins are stripped automatically by `ResilienceSettings.cors_origin_list`.
- **Isolated turn sessions:** Recipe 01 deliberately creates a fresh ADK session per request; durable multi-turn thread memory is introduced cleanly in Recipe 05.

## Failure modes

| Failure Mode | Behavior in Recipe 01 |
|---|---|
| Primary Gemini returns `429` or `503` | Emits `event: provider_failover`, increments `adk_provider_failovers_total`, serves answer from Tier-1 fallback. |
| Primary fails `CIRCUIT_FAILURE_THRESHOLD` times | Circuit opens for `CIRCUIT_COOLDOWN_SECONDS`; subsequent requests skip straight to fallback with `reason: circuit_open`. |
| Upstream returns `400` schema error | Fails fast with `code: invalid_provider_request` — zero wasted fallback calls. |
| All providers fail or circuits open | Emits privacy-safe `code: providers_unavailable`; `/readyz` reports `status: degraded`. |
| Request exceeds `max_budget_usd` | Halts in-loop and emits `code: budget_exceeded` + final `budget` snapshot. |

## Production checklist

- [x] Structured JSON logs with `X-Request-ID` correlation and prompt/secret redaction
- [x] Security headers (`nosniff`, `DENY`, `no-store`) and explicit CORS allowlist
- [x] Sliding-window rate limiter on `POST /agent/run`
- [x] Multi-stage non-root `Dockerfile`
- [x] Disable `ENABLE_CHAOS_HEADERS=false` in production deployments

## Test it

Run the full offline test suite ($0 API spend):

```bash
uv run pytest cookbooks/01-foundation-resilient-adk/tests -v
```

Tests verify health/readiness probes, SSE token streaming, chaos failover (`gemini → claude`), Prometheus failover counters, rate limits, and error privacy (ensuring secrets/tracebacks never leak in SSE errors).
