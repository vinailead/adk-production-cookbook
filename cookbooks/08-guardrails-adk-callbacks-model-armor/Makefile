.PHONY: dev test

dev:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r08_guardrails.main:app --reload --port 8008

test:
	uv run pytest tests -v
