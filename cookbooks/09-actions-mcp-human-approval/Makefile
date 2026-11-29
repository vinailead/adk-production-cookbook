.PHONY: dev test

dev:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r09_actions_mcp.main:app --reload --port 8009

test:
	uv run pytest tests -v
