# Domain Knowledge & Typed Citations

> **Recipe 02 of 10** · Pillar: **Knowledge** · Domain: **CloudPulse Support & Billing Copilot**

Recipe 01 gave you a resilient, observable ADK agent. Ask it about CloudPulse's Pro seat overage price or 30-day annual refund cutoff, however, and an ungrounded LLM will guess.

This recipe adds a **compiled hybrid knowledge layer** over CloudPulse's SLA, billing, refund, API quota, and security policies — returning **typed per-field citations** (`doc_id`, `section`, `effective_date`, `quote`) over SSE and enforcing an explicit `not_determinable` boundary when no verified document supports the question.

## What you'll build

A FastAPI + Google ADK service (`port 8002`) extending Recipe 01 with:

- **Curated Policy Artifacts (`data/cloudpulse_kb.json`)** — 6 versioned CloudPulse enterprise policy records with `doc_id`, `effective_date`, and canonical `quote` fields.
- **Hybrid Retrieval (`CloudPulseKnowledgeStore`)** — combines SQLite FTS5 BM25 lexical ranking with deterministic cosine similarity (swappable for Vertex AI RAG Engine / AlloyDB `pgvector` in cloud deployments) so `make dev-r02` runs locally with zero external SaaS dependencies.
- **Native ADK Function Tool (`search_cloudpulse_kb`)** — called by the ADK `LlmAgent` before answering, emitting typed `event: sources` SSE frames to the client.
- **Explicit `not_determinable` Gate** — queries below the relevance threshold return zero citations and trigger an explicit refusal instead of hallucinated numbers.
- **`GET /knowledge/docs`** — inspect the currently compiled corpus metadata.

```mermaid
flowchart LR
  Q["User Question"] --> ADK["ADK LlmAgent (ResilientLlm)"]
  ADK -->|"Tool Call: search_cloudpulse_kb"| Hybrid["Hybrid Store (SQLite FTS5 + Vector Cosine)"]
  Hybrid -->|"score >= 0.20"| Cit["Typed Citations -> SSE event: sources"]
  Hybrid -->|"score < 0.20"| ND["status: not_determinable (Explicit Refusal)"]
  Cit --> ADK
  ND --> ADK
```

## Prerequisites

- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- Zero external vector DB or paid API keys required in default `PROVIDER_MODE=mock`.

## Run it

```bash
# Start Recipe 02 locally on :8002
make dev-r02

# Inspect compiled policy corpus
curl http://localhost:8002/knowledge/docs

# Ask a supported SLA policy question
curl -N -X POST http://localhost:8002/agent/run \
  -H "Content-Type: application/json" \
  -d '{"message":"What SLA credit percentage applies if Pro uptime drops below 99.5%?"}'

# Ask an unsupported out-of-domain question -> explicit not_determinable
curl -N -X POST http://localhost:8002/agent/run \
  -H "Content-Type: application/json" \
  -d '{"message":"What is the recipe for dark chocolate souffle?"}'
```

## Walk-through

### 1. Why Compiled Artifacts Beat Raw PDF Chunks
Dumping raw 1,000-token PDF splits into context invites subtle citation drift ("which amendment was in effect?"). Each compiled CloudPulse artifact stores `doc_id`, `section`, `effective_date`, and a concise canonical `quote` so downstream UIs and auditors can verify every claim against a single immutable ID.

### 2. Request-Scoped Citation Sink
Because ADK invokes `search_cloudpulse_kb` asynchronously inside `Runner.run_async`, Recipe 02 captures tool citations via a request-scoped `ContextVar` (`_REQUEST_CITATIONS`) and emits them on the SSE stream as `event: sources` right before answer tokens stream.

## Design decisions

- **Evidence-only answers:** No silent defaults or fabricated policy rules. Unsupported questions return `grounding_status: "not_determinable"` in both `event: sources` and `event: done`.
- **Hybrid lexical + vector fusion:** Pure cosine search misses exact codes (`CP-SLA-001`, `99.5%`, `SOC 2`), while pure BM25 misses morphological variants. Combining FTS5 BM25 (`0.55`) + trigram cosine (`0.45`) with a lexical/semantic floor eliminates false positives.
- **Inherited resilience:** Tool-calling round trips run through `ResilientLlm`, so even if Gemini fails mid-turn, Claude/Ollama completes the grounded answer with the same tool schema.

## Failure modes

| Failure Mode | Mitigation |
|---|---|
| Out-of-domain question triggers weak vector match | Relevance floor (`min_score=0.20`) + lexical check drops noisy matches and emits `not_determinable`. |
| Stale policy document | Every citation carries `effective_date`; live incidents and recent changes are addressed in Recipe 03. |
| Primary LLM outage during tool synthesis | `ResilientLlm` cascades to Tier-1 fallback and preserves tool results in ADK session events. |

## Production checklist

- [x] Typed per-field citations emitted on `event: sources`
- [x] Explicit `not_determinable` path tested in CI
- [x] `/readyz` verifies both healthy providers and non-empty KB index
- [x] Multi-stage Dockerfile and zero-spend offline tests

## Test it

```bash
uv run pytest cookbooks/02-knowledge-compiled-rag/tests -v
```
