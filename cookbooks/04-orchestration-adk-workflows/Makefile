.PHONY: dev test curl

dev:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r04_orchestration.main:app --reload --port 8004

test:
	uv run pytest tests -v

curl:
	curl -N -X POST http://localhost:8004/agent/run \
	  -H "Content-Type: application/json" \
	  -d '{"message":"Is US-East API degraded right now, and what SLA credit applies to Pro workspaces?"}'
