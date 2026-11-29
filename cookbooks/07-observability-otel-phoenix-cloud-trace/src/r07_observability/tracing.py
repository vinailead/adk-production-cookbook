"""OpenTelemetry SDK TracerProvider with span redaction and feedback store."""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from adk_resilience import redact_secrets
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult

MAX_SPAN_TEXT_CHARS = 120


def redact_span_value(text: str) -> str:
    """Strictly redact secrets and cap span attribute length below 140 chars."""
    clean = redact_secrets(text)
    if len(clean) > MAX_SPAN_TEXT_CHARS:
        return clean[:MAX_SPAN_TEXT_CHARS] + "...[REDACTED_LEN]"
    return clean


class RingBufferSpanExporter(SpanExporter):
    """Captures finished OpenTelemetry spans in-memory for /traces inspection and CI assertions."""

    def __init__(self, max_traces: int = 100) -> None:
        self._trace_order: deque[str] = deque(maxlen=max_traces)
        self._spans_by_trace: dict[str, list[dict[str, Any]]] = {}
        self._feedback_by_trace: dict[str, list[dict[str, Any]]] = {}

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        for span in spans:
            trace_id = f"{span.context.trace_id:032x}"
            span_id = f"{span.context.span_id:016x}"
            parent_id = f"{span.parent.span_id:016x}" if span.parent else None
            duration_ms = round(((span.end_time or 0) - (span.start_time or 0)) / 1_000_000.0, 2)
            attrs: dict[str, Any] = {}
            for k, v in (span.attributes or {}).items():
                attrs[k] = redact_span_value(v) if isinstance(v, str) else v

            if trace_id not in self._spans_by_trace:
                if len(self._trace_order) == self._trace_order.maxlen:
                    evicted = self._trace_order[0]
                    self._spans_by_trace.pop(evicted, None)
                    self._feedback_by_trace.pop(evicted, None)
                self._trace_order.append(trace_id)
                self._spans_by_trace[trace_id] = []

            self._spans_by_trace[trace_id].append(
                {
                    "name": span.name,
                    "span_id": span_id,
                    "parent_span_id": parent_id,
                    "duration_ms": duration_ms,
                    "attributes": attrs,
                }
            )
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None

    def add_feedback(self, *, trace_id: str, score: int, comment: str = "") -> dict[str, Any]:
        entry = {
            "trace_id": trace_id,
            "score": score,
            "comment": redact_span_value(comment) if comment else "",
            "recorded_at": datetime.now(UTC).isoformat(),
        }
        self._feedback_by_trace.setdefault(trace_id, []).append(entry)
        return entry

    def list_traces(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for tid in reversed(self._trace_order):
            spans = self._spans_by_trace.get(tid, [])
            result.append(
                {
                    "trace_id": tid,
                    "span_count": len(spans),
                    "root_span": spans[-1]["name"] if spans else "unknown",
                    "feedback_count": len(self._feedback_by_trace.get(tid, [])),
                }
            )
        return result

    def get_trace(self, trace_id: str) -> dict[str, Any] | None:
        spans = self._spans_by_trace.get(trace_id)
        if spans is None:
            return None
        return {
            "trace_id": trace_id,
            "spans": spans,
            "feedback": self._feedback_by_trace.get(trace_id, []),
        }


def build_tracer(service_name: str) -> tuple[TracerProvider, RingBufferSpanExporter]:
    exporter = RingBufferSpanExporter(max_traces=100)
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    return provider, exporter
