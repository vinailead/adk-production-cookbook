.PHONY: dev test

dev:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r05_short_memory.main:app --reload --port 8005

test:
	uv run pytest tests -v
