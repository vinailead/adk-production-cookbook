.PHONY: dev test

dev:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} MEMORY_DB_PATH=$${MEMORY_DB_PATH:-/tmp/cloudpulse_r06_memory.db} uv run uvicorn r06_long_memory.main:app --reload --port 8006

test:
	uv run pytest tests -v
