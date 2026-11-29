# OpenTelemetry Tracing with Phoenix & Cloud Trace

> **Recipe 07 of 10** · Pillar: **Observability** · Domain: **CloudPulse Support & Billing Copilot**

Prometheus answers aggregate service questions (*"what is p99 latency?"*), but cannot explain why *one specific billing answer* was slow, triggered failover, or missed a policy document.

This recipe adds **OpenTelemetry (`opentelemetry-sdk`) execution trees** (`agent.run` root span + `tool.search_cloudpulse_kb` + `llm.provider_failover` child spans) with strict span redaction (`<=120` chars + secret scrubbing) and human feedback correlation via `POST /feedback`.

## What you'll build
- Real OpenTelemetry spans captured locally via `RingBufferSpanExporter` (and OTLP-ready for **Arize Phoenix** or **Google Cloud Trace**).
- `GET /traces` and `GET /traces/{trace_id}` to inspect complete span trees and latencies live.
- `POST /feedback` attaching thumbs-up (`+1`) / thumbs-down (`-1`) feedback directly onto `trace_id`.

## Prerequisites
- Python 3.12+ and `uv`. Zero external SaaS required locally.

## Run it
```bash
make dev-r07   # http://localhost:8007
```

## Design decisions
- **Span redaction below 140 chars:** Every prompt or comment attached to a span passes through `redact_span_value()` (secret scrubbing + 120-char truncation) so raw customer transcripts and API keys never leak into trace backends.

## Failure modes
- **Trace explosion in memory:** `RingBufferSpanExporter` bounds in-memory retention (`maxlen=100`) so local dev processes cannot OOM.

## Test it
```bash
uv run pytest cookbooks/07-observability-otel-phoenix-cloud-trace/tests -v
```
