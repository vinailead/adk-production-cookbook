.PHONY: dev test benchmark

dev:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn bp_aegis_auditor.main:app --reload --port 8021

test:
	uv run pytest tests -v

benchmark:
	curl -s -X POST http://localhost:8021/benchmark/stages -H "Content-Type: application/json" -d '{"runtime":"google-adk"}' | python3 -m json.tool
