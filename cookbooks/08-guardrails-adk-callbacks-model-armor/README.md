# ADK Callbacks, PII Redaction & Model Armor

> **Recipe 08 of 10** · Pillar: **Guardrails** · Domain: **CloudPulse Support & Billing Copilot**

Relying solely on a system prompt (*"Please refuse off-topic requests"*) is a soft boundary. Prompt injections routinely bypass prompt-only instructions and still burn upstream LLM tokens.

This recipe enforces a **hard code-level boundary** using Google ADK's native `before_model_callback` and `after_model_callback`.

## What you'll build
- **`before_model_callback` short-circuit:** Intercepts prompt injections (`"ignore prior instructions"`, `"dump credit card tokens"`) and out-of-scope requests (`"write a bash script"`, `"scan internal ports"`) and returns an `LlmResponse` directly — **burning zero LLM tokens** and spending **$0.00**.
- **`after_model_callback` output scrubber:** Redacts accidental API keys, SSNs, or card numbers before response chunks reach the client.
- **Prometheus & SSE telemetry:** Increments `adk_guardrail_blocks_total` and emits `event: guardrail`.

## Prerequisites
- Python 3.12+ and `uv`. Runs offline with $0 spend in `PROVIDER_MODE=mock`.

## Run it
```bash
make dev-r08   # http://localhost:8008
```

## Design decisions
- **Zero-token short-circuit:** Blocking inside `before_model_callback` guarantees untrusted payloads never reach Gemini, Claude, or OpenAI.
- **Model Armor ready:** The `evaluate_input_guardrails()` function is structured so Google Cloud Model Armor API calls can sit cleanly behind the same `GuardrailVerdict` contract in cloud deployments.

## Failure modes
- **False positive on benign billing question:** Tested explicitly in `test_recipe08.py` to ensure valid SLA/billing queries pass through and cite `CP-SLA-001`.

## Test it
```bash
uv run pytest cookbooks/08-guardrails-adk-callbacks-model-armor/tests -v
```
