# ADR-003: Zero-Spend Offline Verification & Chaos Testing

- **Status:** Accepted
- **Date:** 2026-11-29

## Context
Agent repositories often become un-runnable for reviewers or un-testable in CI because they require live paid API keys just to boot, test, or demonstrate failover behavior.

## Decision
1. Every recipe defaults to `PROVIDER_MODE=mock`, pairing two `DeterministicMockLlm` tiers (`gemini-mock` primary → `claude-mock` fallback) so the complete ADK Runner + SSE + circuit breaker + citations + grounding pipeline runs locally with **$0 spend**.
2. When `ENABLE_CHAOS_HEADERS=true` (local/dev only), requests may include `X-Simulate-Provider-Failure: gemini` to deterministically inject a `503 Service Unavailable` on the primary tier and verify live failover in both `/play` and `pytest`.
3. CI workflows run strictly offline with dummy placeholder secrets and never invoke external paid APIs.

## Consequences
- Reviewers can clone, run `make test`, boot `make dev-r01` + `make portal-dev`, and test live provider failover in under 2 minutes with zero API keys.
- Switching to live models requires only setting `PROVIDER_MODE=live` and exporting real keys in `.env`.
