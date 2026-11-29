.PHONY: dev test

dev:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} MEMORY_DB_PATH=$${MEMORY_DB_PATH:-/tmp/cloudpulse_blueprint_memory.db} uv run uvicorn bp_cloudpulse_ops.main:app --reload --port 8020

test:
	uv run pytest tests -v
