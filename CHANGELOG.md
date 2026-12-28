# Changelog

All notable changes to **ADK Production Cookbooks** are documented here, traced directly to repository history.

---

## [Unreleased]

### Added
- Enterprise ADLC documentation: [`docs/PRD.md`](docs/PRD.md), [`docs/SDD.md`](docs/SDD.md), `CHANGELOG.md`, and safe [`.env.example`](.env.example).

---

## [Phase 4] — 2026-11-29

### Added
- **Blueprint 02 — Aegis Dual-Runtime Compliance Auditor** (`ae3b638`, PR #1): Added dual-runtime architecture combining Google ADK + LangGraph across 4 forkable stages on port `8021` (`make dev-aegis`).

---

## [Phase 1–3] — Initial Public Release

### Added
- **10-Recipe ADLC Arc** (`a1c3517`): Runnable FastAPI + Google ADK services (`01-foundation-resilient-adk` through `10-simulation-adk-eval-ci-gate`) sharing `packages/adk-resilience`.
- **Blueprint 01 — CloudPulse Ops Command Center**: Unified command center combining all 10 pillars on port `8020`.
- **Zero-Spend Offline Verification & Chaos Testing**: `PROVIDER_MODE=mock` (`DeterministicMockLlm`), `X-Simulate-Provider-Failure` chaos failover headers, Recipe 10 8-scenario CI release gate, and docs-as-code Next.js portal.
