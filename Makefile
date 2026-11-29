.PHONY: help setup validate build-content lint test eval-gate portal-dev portal-build dev-r01 dev-r02 dev-r03 dev-r04 dev-r05 dev-r06 dev-r07 dev-r08 dev-r09 dev-r10 dev-blueprint dev-aegis compose-up compose-down

help:
	@echo "ADK Production Cookbooks — Complete 10-Recipe Arc + Flagship Blueprint"
	@echo "  make setup          Install Python (uv) and Portal (npm) dependencies"
	@echo "  make validate       Validate all 10 recipes & blueprint against JSON Schema"
	@echo "  make build-content  Compile cookbooks + blueprints into portal content"
	@echo "  make lint           Run ruff linter across packages, cookbooks, and blueprints"
	@echo "  make test           Run full offline pytest suite ($0 API spend)"
	@echo "  make eval-gate      Run Recipe 10 8-scenario pre-production CI release gate"
	@echo "  make portal-dev     Start Next.js portal on http://localhost:3000"
	@echo "  make dev-r01..r10   Run Recipes 01-10 locally on ports 8001-8010"
	@echo "  make dev-blueprint  Run Flagship CloudPulse Ops Command Center on :8020"
	@echo "  make compose-up     Start portal + all backends via Docker Compose"

setup:
	uv sync --all-packages --dev
	npm --prefix portal install

validate:
	npm run validate

build-content:
	npm run build:content

lint:
	uv run ruff check packages cookbooks blueprints

test:
	uv run pytest -v

eval-gate:
	PROVIDER_MODE=mock uv run python -m r10_eval_gate.cli --min-pass-rate 1.0

portal-dev:
	npm run portal:dev

portal-build:
	npm run portal:build

dev-r01:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r01_foundation.main:app --reload --port 8001

dev-r02:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r02_knowledge.main:app --reload --port 8002

dev-r03:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r03_grounding.main:app --reload --port 8003

dev-r04:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r04_orchestration.main:app --reload --port 8004

dev-r05:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r05_short_memory.main:app --reload --port 8005

dev-r06:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} MEMORY_DB_PATH=$${MEMORY_DB_PATH:-/tmp/cloudpulse_r06_memory.db} uv run uvicorn r06_long_memory.main:app --reload --port 8006

dev-r07:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r07_observability.main:app --reload --port 8007

dev-r08:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r08_guardrails.main:app --reload --port 8008

dev-r09:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r09_actions_mcp.main:app --reload --port 8009

dev-r10:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r10_eval_gate.main:app --reload --port 8010

dev-blueprint:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} MEMORY_DB_PATH=$${MEMORY_DB_PATH:-/tmp/cloudpulse_blueprint_memory.db} uv run uvicorn bp_cloudpulse_ops.main:app --reload --port 8020

dev-aegis:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn bp_aegis_auditor.main:app --reload --port 8021

compose-up:
	docker compose up --build

compose-down:
	docker compose down
