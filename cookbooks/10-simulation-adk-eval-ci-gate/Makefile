.PHONY: dev test gate

dev:
	PROVIDER_MODE=$${PROVIDER_MODE:-mock} uv run uvicorn r10_eval_gate.main:app --reload --port 8010

test:
	uv run pytest tests -v

gate:
	PROVIDER_MODE=mock uv run python -m r10_eval_gate.cli --min-pass-rate 1.0
