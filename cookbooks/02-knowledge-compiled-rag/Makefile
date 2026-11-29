.PHONY: dev test curl

dev:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r02_knowledge.main:app --reload --port 8002

test:
	uv run pytest tests -v

curl:
	curl -N -X POST http://localhost:8002/agent/run \
	  -H "Content-Type: application/json" \
	  -d '{"message":"What SLA credit percentage applies if Pro uptime drops below 99.5%?"}'
