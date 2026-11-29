.PHONY: dev test curl

dev:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r03_grounding.main:app --reload --port 8003

test:
	uv run pytest tests -v

curl:
	curl -N -X POST http://localhost:8003/agent/run \
	  -H "Content-Type: application/json" \
	  -H "X-Simulate-Provider-Failure: gemini" \
	  -d '{"message":"Is CloudPulse US-East API degraded right now, and would Pro workspaces qualify for SLA credits?"}'
