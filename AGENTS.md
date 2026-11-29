# AGENTS.md — AI-Assisted Engineering & ADLC Operating Rules

This repository is engineered using an explicit **AI Development Lifecycle (ADLC)** workflow. Both human engineers and AI coding agents contributing to this repo follow these hard rules.

## 1. Cost & Live Provider Boundaries
- **Zero unapproved paid API spend:** All default local runs (`PROVIDER_MODE=mock`) and all CI jobs must pass with **$0 external LLM calls**.
- **Never commit secrets or real API keys.** CI workflows use dummy placeholder values only.
- **In-loop budget enforcement:** Every LLM call path must execute through `adk_resilience.BudgetGuard`, tracking billed attempts including retried/failed calls before invoking the next provider.

## 2. Docs-as-Code Single Source of Truth
- Every runnable recipe lives under `cookbooks/<NN>-<slug>/` and MUST contain:
  - `recipe.json` valid against `schemas/recipe.schema.json`
  - `README.md` following the production recipe template (What you'll build, Prerequisites, Run it, Walk-through, Design decisions, Failure modes, Production checklist, Test it)
  - `Makefile`, multi-stage `Dockerfile`, `.env.example`, `pyproject.toml`, `app/`, and offline `tests/`
- Never hand-edit generated files in `portal/src/generated/`. Run `npm run validate && npm run build:content` instead.

## 3. Production Hygiene & Security Parity
- Every recipe service exposes `POST /agent/run` (SSE), `GET /healthz`, `GET /readyz`, `GET /providers`, and `GET /metrics`.
- Every endpoint applies input sanitization, recursive output sanitization, PII/secret redaction, rate limiting, security headers, and strict CORS allowlists.
- Never leak stack traces, upstream auth headers, or raw exception internals in HTTP or SSE error payloads (`test_error_privacy.py` is mandatory in every cookbook).
- Never invent unsupported facts in RAG/grounding recipes: when KB/live evidence does not support an answer, surface `not_determinable` explicitly.

## 4. Verification Before Merge
1. `npm run validate` — JSON Schema validation for all recipes & roadmap items.
2. `uv run ruff check packages cookbooks` — lint & style check.
3. `uv run pytest` — full offline unit + chaos failover + error privacy test suite.
4. `npm --prefix portal run build` — production Next.js portal build.
