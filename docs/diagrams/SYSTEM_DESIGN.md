# System Design — ADK Production Cookbooks (`CloudPulse` & `Aegis`)

![ADK Production Cookbooks System Design Diagram](system-design.svg)

- **Editable Whiteboard Source:** [`system-design.excalidraw`](system-design.excalidraw) *(open at [excalidraw.com](https://excalidraw.com) or with the VS Code / Antigravity Excalidraw extension)*
- **Related Docs:** [`../architecture.md`](../architecture.md) · [`../PRD.md`](../PRD.md) · [`../SDD.md`](../SDD.md)

---

## Architecture Trade-Offs: Why Design X Over Design Y

| Decision Area | Chosen (X) | Rejected Alternative (Y) | Why X Works Better Here | When You'd Switch to Y |
| :--- | :--- | :--- | :--- | :--- |
| **Provider Resilience** | `ResilientLlm` 4-tier failover (`Gemini` → `Claude` → `OpenAI` → `Ollama`/`Mock`) + circuit breaker | Single-vendor SDK calls | Eliminates `429`/`503`/timeout single points of failure and emits typed `provider_failover` SSE events to operators and diagnostics UIs. | Strict contractual data-residency lock-in to one cloud vendor's private endpoint. |
| **Shared Infrastructure** | Single `packages/adk-resilience` spine imported by all 10 recipes + 2 blueprints | Copy-pasting FastAPI/security/SSE boilerplate per recipe | Keeps each recipe focused on **one new agentic pillar** while guaranteeing consistent rate limits, security headers, `BudgetGuard`, and error privacy. | Independent polyglot microservices owned by separate teams. |
| **CI & Chaos Verification** | `PROVIDER_MODE=mock` (`DeterministicMockLlm`) + `X-Simulate-Provider-Failure` chaos headers | Live paid API calls in CI | Runs the full 8-scenario release gate, failover tests, and error-privacy checks deterministically at **`$0` API spend** with zero rate-limit flakiness. | Separate scheduled staging evals against live models (manual/budget-capped). |
| **Safety Guardrails** | ADK `before_model_callback` / `after_model_callback` | Post-hoc output filtering only | Blocks prompt-injection and off-topic requests at **0 LLM attempts** (saving latency and spend) before the model ever runs. | Pair with external Model Armor / WAF when exposed to untrusted internet traffic. |
| **Mutating Actions (Billing)** | `propose_billing_action` (LLM proposes) → `POST /approvals/{id}` (`409 Conflict` idempotency) | Letting the LLM execute refunds directly | Prevents hallucinated or prompt-injected financial losses while guaranteeing duplicate approval clicks never double-refund. | Low-risk read-only actions (`TIER_0`) can auto-execute without human approval. |
| **Documentation Pipeline** | Docs-as-code (`recipe.json` validated by JSON Schema → compiled into Next.js portal) | Hand-maintained docs separate from runnable code | Eliminates drift between READMEs, ports, starter prompts, and the live `/play` console. | Large editorial CMS teams managing non-technical marketing copy. |
