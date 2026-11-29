.PHONY: dev test curl

dev:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r01_foundation.main:app --reload --port 8001

test:
	uv run pytest tests -v

curl:
	curl -N -X POST http://localhost:8001/agent/run \
	  -H "Content-Type: application/json" \
	  -H "X-Simulate-Provider-Failure: gemini" \
	  -d '{"message":"How does multi-provider failover work during a Gemini outage?"}'
