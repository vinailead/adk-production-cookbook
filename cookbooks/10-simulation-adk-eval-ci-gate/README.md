# Pre-Production ADK Eval & Synthetic CI Release Gate

> **Recipe 10 of 10** · Pillar: **Simulation & Eval** · Domain: **CloudPulse Support & Billing Copilot**

You have built, grounded, orchestrated, remembered, traced, guarded, and gated MCP actions. Before shipping to production, you need an automated **ADLC Release Gate** proving that a prompt edit, model swap, or dependency upgrade hasn't silently broken grounding, failover, guardrails, budget caps, or approval safety.

## What you'll build
- **8-Scenario Multi-Persona Evaluation Suite (`data/eval_scenarios.json`):** Covers grounded SLA citations, `not_determinable` refusals, live hybrid grounding **under forced Gemini 503 failover**, prompt-injection and off-topic red-teaming at 0 LLM attempts, MCP manager-approval boundaries, in-loop budget halts, and secret privacy redaction.
- **On-Demand Simulation API (`POST /simulate`, `GET /eval/runs`):** Run the full or category-filtered suite against the live ADK services in-process and inspect per-check pass/fail scores.
- **CI Release Gate CLI (`python -m r10_eval_gate.cli`):** Exits non-zero if `pass_rate < min_pass_rate` OR if any critical security/privacy/approval check fails — wired straight into `.github/workflows/ci.yml`.

## Prerequisites
- Python 3.12+ and `uv`. Runs offline at $0 API spend.

## Run it
```bash
# Run the CI release gate from CLI
make eval-gate

# Or launch the interactive Recipe 10 service on :8010
make dev-r10
```

## Design decisions
- **Zero-tolerance critical gate:** Passing 7/8 scenarios (87.5%) still fails the release if the 1 failure is a guardrail bypass, secret leak, or unapproved MCP execution.
- **Real ADK ASGI execution:** Scenarios execute full FastAPI + Google ADK `Runner` HTTP/SSE paths via `httpx.ASGITransport` instead of mocking out the framework.

## Failure modes
- **Metric gaming / silent regressions:** Every assertion checks concrete structural SSE artifacts (`doc_id`, `failover_occurred`, `budget.attempts == 0`, `mcp_receipt_id is None`), not vague LLM-judge vibes.

## Test it
```bash
uv run pytest cookbooks/10-simulation-adk-eval-ci-gate/tests -v
```
