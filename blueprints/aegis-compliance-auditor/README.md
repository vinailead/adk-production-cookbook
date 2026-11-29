# Aegis — Dual-Runtime Compliance Auditor (Prototype → Production)

> **Reference Blueprint 02** · Domain: **Regulatory & Security Compliance** · Port: `:8021`

Aegis is a production-ready starting point for enterprise AI agents modeled on the **"From Prototype to Production"** maturity progression — shipping **4 forkable maturity stages** across **BOTH Google ADK and LangGraph** runtimes side by side so engineering teams can benchmark, compare, and fork the exact stage they need.

## Standard Framework Stack Mapping

| Pillar | Google Ecosystem (Primary) | Partner / Standard Adapter | What It Proves in Aegis |
|---|---|---|---|
| **Orchestration & Observability** | Google ADK (`LlmAgent`, `Runner`) + OpenTelemetry | **LangGraph `StateGraph`** (Deep Agent nodes) + **LangSmith-compatible** span trees | Run identical prompts on `google-adk` OR `langgraph` with full prompt, tool, failover, and latency visibility |
| **Knowledge Retrieval** | Vertex AI RAG / SQLite FTS5 Hybrid Store | **Pinecone Nexus** compatible compiled artifact adapter | Audits 8 enterprise SOPs (`SOP-IAM-001`..`SOP-LOG-008`) against 6 frameworks (`GDPR`, `EU AI Act`, `PCI-DSS 4.0`, `HIPAA`, `SOC 2`, `NIST AI RMF`) with typed citations |
| **Live Grounding** | ADK `google_search` + live regulatory feed | **Tavily** compatible live search with **source reliability filtering** | Incorporates verified Tier-1 advisories (`EDPB`, `EU AI Office`, `PCI SSC`) while automatically filtering out untrusted Tier-3 web rumors (`BLOG-RUMOR-999`) |
| **Guardrails & Simulation** | ADK `before_model_callback` + `adk eval` | **Guardrails AI** boundary + **Snowglobe-style** 4-stage simulation benchmark | Blocks prompt-injection audit tampering at `0` LLM attempts and benchmarks `01_prototype → 04_production` side by side |
| **Controlled Actions & Failover** | ADK MCP boundary + `ResilientLlm` (`Gemini → Claude → OpenAI → Ollama`) | Human-approved **Jira MCP** remediation ledger | Agent proposes remediation tickets; FastAPI enforces sign-off, `409` idempotency, and immutable audit logs |

## The 4 Forkable Stages

| Stage | Forkable Spec | Capabilities Enabled | Expected 6-Scenario Benchmark Score |
|---|---|---|---|
| **`01_prototype`** | `stages/stage_01_prototype.py` | Minimal single agent, single model, no KB, no live search, no guardrails | Baseline (exposes ungrounded guesses, injection risk, and single-provider outages) |
| **`02_grounded`** | `stages/stage_02_grounded.py` | + Compiled SOP/Reg KB + Reliability-filtered live advisories + `not_determinable` refusal | Detects GDPR/PCI gaps & filters rumors, but still vulnerable to injection & failover outages |
| **`03_optimized`** | `stages/stage_03_optimized.py` | + Deep multi-step orchestration + OTel/LangSmith spans + Multi-provider failover (`Gemini → Claude`) | Survives chaos failover + traces every span, still lacks hard guardrails & MCP tickets |
| **`04_production`** | `stages/stage_04_production.py` | + Hard zero-token Guardrails + Human-Approved Jira MCP remediation + BudgetGuard | **6 / 6 (100%) PASS** on both **Google ADK** and **LangGraph** runtimes |

```mermaid
flowchart LR
  S1["01_prototype (Single Agent)"] --> S2["02_grounded (+KB +Tavily Reliability Filter)"]
  S2 --> S3["03_optimized (+Deep Graph +OTel/LangSmith +Failover)"]
  S3 --> S4["04_production (+Guardrails +HITL Jira MCP +Simulation Gate)"]
```

## Run it locally ($0 API spend)

```bash
# Terminal 1: Start Aegis Dual-Runtime Compliance Auditor on :8021
make dev-aegis

# Terminal 2: Launch Next.js Portal on :3000
make portal-dev
# Open http://localhost:3000/blueprints/aegis-compliance-auditor/play
```

Click **"Run 4-Stage Benchmark"** in `/play` to compare `01_prototype → 02_grounded → 03_optimized → 04_production` live on either **Google ADK** or **LangGraph**!

## Test it

```bash
uv run pytest blueprints/aegis-compliance-auditor/tests -v
```
