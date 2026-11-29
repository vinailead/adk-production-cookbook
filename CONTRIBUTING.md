# Contributing to ADK Production Cookbooks

Thank you for contributing! This repository follows a docs-as-code **AI Development Lifecycle (ADLC)** workflow.

## Adding a New Recipe

1. Scaffold from the production-shaped template:
   ```bash
   npm run new:cookbook -- 11 my-new-capability MyPillar
   ```
2. Add the package to `pyproject.toml` (`[tool.uv.workspace]` and `testpaths`) and run `uv sync --all-packages --dev`.
3. Every recipe **must** include:
   - Valid `recipe.json` conforming to `schemas/recipe.schema.json` (unique `number`, `slug`, and `port`)
   - Complete `README.md` with all required engineering sections (`What you'll build`, `Prerequisites`, `Run it`, `Design decisions`, `Failure modes`, `Test it`)
   - `GET /`, `/healthz`, `/readyz`, `/providers`, `/metrics`, and `POST /agent/run` (SSE)
   - Offline `pytest` suite (`PROVIDER_MODE=mock`, $0 API spend) including `test_error_privacy.py`

## Verification Checklist Before Opening a PR

All checks must pass completely offline with **$0 API spend**:

```bash
make validate      # JSON Schema + README structure + unique ports
make build-content # Compile cookbooks + blueprints into portal/src/generated/content.json
make lint          # ruff check packages cookbooks blueprints
make test          # Full pytest suite across core, recipes, and blueprint
make eval-gate     # Recipe 10 8-scenario pre-production CI release gate
make portal-build  # Next.js production build & TypeScript check
```

Never commit `.env` files, real API keys, SQLite `.db` files, or hand-edited files under `portal/src/generated/`.
