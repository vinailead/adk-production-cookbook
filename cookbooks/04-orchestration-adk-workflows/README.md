# Deterministic Routing & ADK Workflow Agents

> **Recipe 04 of 10** · Pillar: **Orchestration** · Domain: **CloudPulse Support & Billing Copilot**

Recipes 01–03 proved resilience, static KB citations, and live status grounding. The next production bottleneck is **unbounded orchestration latency**: letting an LLM freely decide whether to call 1, 2, or 5 tools on every turn wastes time-to-first-token (TTFT) and tokens.

This recipe applies **"code decides, models explain"** using a deterministic router in front of Google ADK's `LlmAgent`, `ParallelAgent`, and `SequentialAgent`.

## What you'll build

A FastAPI + Google ADK service (`port 8004`) that:
- Classifies each incoming query deterministically into `direct_policy` (256 token cap), `direct_status` (256 token cap), or `deliberate_parallel` (512 token cap).
- Emits an explicit `event: route` SSE frame before invoking any model so clients and traces see the exact execution plan immediately.
- Runs `ParallelAgent` (`policy_specialist` + `status_specialist` concurrently) feeding into a `SequentialAgent` `synthesizer_agent` only for compound live + policy questions.

```mermaid
flowchart LR
  Q["POST /agent/run"] --> R["Deterministic Router (classify_route)"]
  R -->|"Policy only"| P["direct_policy LlmAgent (cap 256)"]
  R -->|"Status only"| S["direct_status LlmAgent (cap 256)"]
  R -->|"Compound"| PAR["ADK ParallelAgent (Policy || Status)"]
  PAR --> SYN["ADK SequentialAgent -> synthesizer_agent (cap 512)"]
```

## Prerequisites
- Python 3.12+ and `uv`. Zero paid API keys required in `PROVIDER_MODE=mock`.

## Run it
```bash
make dev-r04   # http://localhost:8004
```

## Design decisions
- **Deterministic routing before LLM calls:** Zero extra LLM router hop latency on single-intent questions.
- **Parallel fan-out for compound queries:** Running KB retrieval and live status lookup concurrently inside `ParallelAgent` keeps compound latency close to `max(t_kb, t_live)` rather than `t_kb + t_live`.
- **Stream filtering on final author:** Only the `synthesizer_agent` emits user-facing `event: token` frames on compound paths; intermediate specialist drafts stay internal to `session.state`.

## Failure modes
- **Misrouted edge query:** Router defaults safely to `direct_policy` with explicit `not_determinable` fallback instead of spinning in an infinite tool loop.
- **Primary outage inside ParallelAgent:** Every sub-agent shares `ResilientLlm`, so failover cascades transparently even during concurrent execution.

## Test it
```bash
uv run pytest cookbooks/04-orchestration-adk-workflows/tests -v
```
