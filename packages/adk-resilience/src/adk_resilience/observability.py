"""Structured JSON logging, Prometheus metrics, and request observability middleware."""

from __future__ import annotations

import time
import uuid
from typing import Any

import structlog
from prometheus_client import CollectorRegistry, Counter, Histogram, generate_latest
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from adk_resilience.security import redact_secrets


def _redacting_processor(
    _logger: Any, _method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Ensure secrets and long raw prompts never leak into structured logs."""
    cleaned: dict[str, Any] = {}
    for key, val in event_dict.items():
        if isinstance(val, str):
            redacted = redact_secrets(val)
            if len(redacted) > 140 and key in {"prompt", "message", "body", "raw_text"}:
                redacted = redacted[:120] + "...[TRUNCATED]"
            cleaned[key] = redacted
        else:
            cleaned[key] = val
    return cleaned


def configure_logging(service_name: str) -> structlog.stdlib.BoundLogger:
    """Configure structlog to emit clean JSON logs with redaction."""
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.add_log_level,
            _redacting_processor,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    return structlog.get_logger(service=service_name)


class MetricsRegistry:
    """Isolated Prometheus registry per service instance (prevents duplicate metric collisions)."""

    def __init__(self, service_name: str) -> None:
        self.service_name = service_name
        self.registry = CollectorRegistry()
        self.http_requests = Counter(
            "adk_http_requests_total",
            "Total HTTP requests handled by the cookbook service.",
            ["service", "method", "path", "status"],
            registry=self.registry,
        )
        self.http_latency = Histogram(
            "adk_http_request_duration_seconds",
            "HTTP request latency in seconds.",
            ["service", "path"],
            registry=self.registry,
        )
        self.provider_calls = Counter(
            "adk_provider_calls_total",
            "Total LLM provider attempts by status.",
            ["service", "provider", "outcome"],
            registry=self.registry,
        )
        self.provider_failovers = Counter(
            "adk_provider_failovers_total",
            "Total cross-provider failovers triggered.",
            ["service", "from_provider", "to_provider", "reason"],
            registry=self.registry,
        )
        self.budget_spend_usd = Counter(
            "adk_budget_spend_usd_total",
            "Cumulative estimated USD spend across LLM attempts.",
            ["service", "provider"],
            registry=self.registry,
        )
        self.guardrail_blocks = Counter(
            "adk_guardrail_blocks_total",
            "Total requests or outputs blocked or redacted by guardrail callbacks.",
            ["service", "stage", "rule"],
            registry=self.registry,
        )

    def render_prometheus(self) -> bytes:
        return generate_latest(self.registry)


class RequestObservabilityMiddleware(BaseHTTPMiddleware):
    """Attach X-Request-ID, bind structlog context, and record Prometheus HTTP metrics."""

    def __init__(self, app: Any, *, metrics: MetricsRegistry, service_name: str) -> None:
        super().__init__(app)
        self.metrics = metrics
        self.service_name = service_name

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            service=self.service_name,
            path=request.url.path,
            method=request.method,
        )
        start = time.perf_counter()
        status_code = 500
        try:
            response: Response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            elapsed = time.perf_counter() - start
            self.metrics.http_requests.labels(
                service=self.service_name,
                method=request.method,
                path=request.url.path,
                status=str(status_code),
            ).inc()
            self.metrics.http_latency.labels(
                service=self.service_name,
                path=request.url.path,
            ).observe(elapsed)
