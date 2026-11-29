.PHONY: dev test

dev:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r07_observability.main:app --reload --port 8007

test:
	uv run pytest tests -v
