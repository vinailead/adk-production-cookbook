# Live Status & Web Grounding Across Failover

> **Recipe 03 of 10** · Pillar: **Grounding** · Domain: **CloudPulse Support & Billing Copilot**

Recipe 02 grounded answers in curated CloudPulse policies, but a static knowledge base is always a snapshot. It cannot answer *"Is CloudPulse US-East API degraded right now, and would Pro workspaces qualify for SLA credits?"*

There is a second, subtler production trap with multi-provider architectures: Gemini has native `google_search` grounding, **but if Gemini fails over to Claude, OpenAI, or Ollama via `LiteLlm`, provider-proprietary grounding disappears.** This recipe solves both freshness and failover continuity cleanly using provider-agnostic ADK tools.

## What you'll build

A FastAPI + Google ADK service (`port 8003`) combining:

- **Static KB Tool (`search_cloudpulse_kb`)** — inherited directly from Recipe 02 (`origin: "static_kb"`).
- **Live Grounding Tool (`check_live_cloudpulse_status`)** — queries fresh regional incident status (`origin: "live_status"`) and recent billing/security release notes (`origin: "live_updates"`).
- **Hybrid Grounding Classification** — every `event: sources` and `event: done` payload explicitly reports `grounding_mode` (`hybrid`, `live_only`, `static_kb_only`, or `not_determinable`).
- **Failover Continuity** — simulate a Gemini outage (`X-Simulate-Provider-Failure: gemini`) and watch Claude seamlessly call both tools and return the exact same hybrid citations.
- **`GET /grounding/status`** — inspect the current live status & release feed snapshot.

```mermaid
flowchart LR
  Q["User Query (Live + Policy)"] --> ADK["ADK LlmAgent (ResilientLlm)"]
  ADK -->|"Static Policy"| KB["search_cloudpulse_kb (origin: static_kb)"]
  ADK -->|"Freshness"| LIVE["check_live_cloudpulse_status (origin: live_status / live_updates)"]
  KB --> SSE["SSE event: sources (grounding_mode: hybrid)"]
  LIVE --> SSE
  ADK -.->|"Gemini 503 -> Claude"| FB["Same ADK Tool Contract Survives Failover"]
```

## Prerequisites

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- Zero external search API keys required in default `PROVIDER_MODE=mock` (uses local `data/live_status_feed.json`).

## Run it

```bash
# Start Recipe 03 locally on :8003
make dev-r03

# Inspect the live status feed
curl http://localhost:8003/grounding/status

# Hybrid query (live US-East outage + static Pro SLA credit rule) WITH Gemini failover!
curl -N -X POST http://localhost:8003/agent/run \
  -H "Content-Type: application/json" \
  -H "X-Simulate-Provider-Failure: gemini" \
  -d '{"message":"Is CloudPulse US-East API degraded right now, and would Pro workspaces qualify for SLA credits?"}'
```

## Design decisions

- **Never bake volatile operational facts into static vectors:** Incident status, active latency spikes, and weekly release notes belong in a live grounding tool, not re-indexed into vector embeddings every 5 minutes.
- **Provider-agnostic tool contract:** Standard ADK function tools work identically across Gemini, Claude (`LiteLlm`), OpenAI (`LiteLlm`), and Ollama — avoiding silent grounding regressions during cross-provider failover.
- **Explicit source origin tagging:** Every citation marks `origin` (`static_kb`, `live_status`, or `live_updates`) so the UI and end users immediately see which facts are live vs contractual policy.

## Failure modes

| Failure Mode | Mitigation |
|---|---|
| Primary Gemini fails during a live-status query | `ResilientLlm` cascades to Claude/Ollama; ADK invokes `check_live_cloudpulse_status` identically on the fallback model. |
| User asks a hybrid live + policy question | Agent invokes both tools and reports `grounding_mode: "hybrid"` with separated citations. |
| Question matches neither live feed nor static KB | Reports `grounding_mode: "not_determinable"` instead of fabricating outage or policy claims. |

## Production checklist

- [x] Separated static KB (`static_kb`) from live feeds (`live_status` / `live_updates`)
- [x] Verified hybrid grounding survives `X-Simulate-Provider-Failure: gemini`
- [x] `/readyz` reports both `indexed_documents` and `live_feed_version`
- [x] Offline test coverage for hybrid, live-only, failover, and error privacy

## Test it

```bash
uv run pytest cookbooks/03-grounding-live-status/tests -v
```
