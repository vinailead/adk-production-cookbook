# ADR-001: Multi-Provider Failover & Circuit Breaking in Google ADK

- **Status:** Accepted
- **Date:** 2026-11-29

## Context
Production agent systems relying on a single LLM endpoint experience unavoidable rate limits (`429`), transient `503` outages, and regional latency spikes. Meanwhile, naive retry loops compound outages, inflate latency, and waste budget when retrying non-retriable `400` client errors.

## Decision
Implement a shared `ResilientLlm` inheriting from Google ADK's `BaseLlm` inside `packages/adk-resilience`:
1. Wrap an ordered chain of providers: native Google ADK `Gemini` (primary) → `LiteLlm` (`anthropic/...`, `openai/...`, `openrouter/...`) → local `ollama_chat/...` or `DeterministicMockLlm`.
2. **Retriable-only failover:** Cascade only on `429`, `500`, `502`, `503`, `504`, network timeouts, or empty responses. Raise immediately on `400`/schema errors.
3. **Circuit breaker:** Track consecutive retriable failures per provider; open the circuit for `CIRCUIT_COOLDOWN_SECONDS` once threshold is exceeded so subsequent requests skip the unhealthy tier immediately.
4. **In-loop BudgetGuard:** Track spend inside the attempt loop (including billed retries) before dispatching each model call.
5. **Explicit telemetry:** Emit `provider_failover` SSE events and increment `adk_provider_failovers_total{from_provider,to_provider,reason}`.

## Consequences
- Every recipe inherits real multi-provider resilience without duplicating wrapper code.
- Capabilities that rely on provider-specific features (such as Gemini built-in `google_search` in Recipe 03) must declare a provider-agnostic fallback tool when failed over to Claude/OpenAI/Ollama.
