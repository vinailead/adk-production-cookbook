"""FastAPI entrypoint for Recipe 07 — OpenTelemetry Tracing & Feedback."""

from __future__ import annotations

from adk_resilience import (
    InMemoryRateLimiter,
    InputValidationError,
    MetricsRegistry,
    RateLimitExceededError,
    RequestObservabilityMiddleware,
    ResilienceSettings,
    SecurityHeadersMiddleware,
    configure_logging,
    sanitize_input,
)
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from r07_observability.agent import ObservableAgentService


class AgentRunRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=8000)
    thread_id: str = Field(default="demo-thread", min_length=1, max_length=128)
    user_id: str = Field(default="demo-user", min_length=1, max_length=128)
    max_budget_usd: float | None = Field(default=None, gt=0.0, le=1.0)


class FeedbackRequest(BaseModel):
    trace_id: str = Field(..., min_length=8, max_length=64)
    score: int = Field(..., ge=-1, le=1)
    comment: str = Field(default="", max_length=500)


def create_app(settings: ResilienceSettings | None = None) -> FastAPI:
    cfg = settings or ResilienceSettings()
    service_name = "recipe-07-observability"
    logger = configure_logging(service_name)
    metrics = MetricsRegistry(service_name)
    rate_limiter = InMemoryRateLimiter(
        max_requests=cfg.rate_limit_max_requests,
        window_seconds=cfg.rate_limit_window_seconds,
    )
    agent_service = ObservableAgentService(cfg, metrics)

    app = FastAPI(
        title="Recipe 07 — OpenTelemetry Tracing with Phoenix & Cloud Trace",
        version="0.1.0",
        description="Per-run OpenTelemetry span trees with strict redaction and human feedback correlation.",
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestObservabilityMiddleware, metrics=metrics, service_name=service_name)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "X-Request-ID", "X-Simulate-Provider-Failure"],
    )

    @app.get("/")
    async def root() -> dict[str, object]:
        return {
            "service": service_name,
            "recipe": "07-observability-otel-phoenix-cloud-trace",
            "status": "running",
            "play_ui": "http://localhost:3000/recipes/observability-otel-phoenix-cloud-trace/play",
            "endpoints": {
                "docs": "/docs",
                "run_sse": "POST /agent/run",
                "traces": "GET /traces",
                "trace_detail": "GET /traces/{trace_id}",
                "feedback": "POST /feedback",
                "healthz": "/healthz",
                "readyz": "/readyz",
                "providers": "/providers",
                "metrics": "/metrics",
            },
        }

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "service": service_name}

    @app.get("/readyz")
    async def readyz() -> dict[str, object]:
        providers = agent_service.provider_health()
        healthy = any(p["state"] == "closed" for p in providers)
        return {"status": "ready" if healthy else "degraded", "service": service_name, "provider_mode": cfg.provider_mode}

    @app.get("/providers")
    async def list_providers() -> dict[str, object]:
        return {"service": service_name, "provider_mode": cfg.provider_mode, "providers": agent_service.provider_health()}

    @app.get("/traces")
    async def list_traces() -> dict[str, object]:
        return {"service": service_name, "traces": agent_service.trace_exporter.list_traces()}

    @app.get("/traces/{trace_id}")
    async def get_trace(trace_id: str) -> dict[str, object]:
        trace = agent_service.trace_exporter.get_trace(trace_id)
        if trace is None:
            raise HTTPException(status_code=404, detail="Trace not found.")
        return trace

    @app.post("/feedback")
    async def submit_feedback(payload: FeedbackRequest) -> dict[str, object]:
        if agent_service.trace_exporter.get_trace(payload.trace_id) is None:
            raise HTTPException(status_code=404, detail="Trace not found.")
        entry = agent_service.trace_exporter.add_feedback(
            trace_id=payload.trace_id, score=payload.score, comment=payload.comment
        )
        return {"recorded": True, "feedback": entry}

    @app.get("/metrics", response_class=PlainTextResponse)
    async def prometheus_metrics() -> PlainTextResponse:
        return PlainTextResponse(content=metrics.render_prometheus().decode("utf-8"), media_type="text/plain; version=0.0.4; charset=utf-8")

    @app.post("/agent/run")
    async def run_agent(
        payload: AgentRunRequest,
        request: Request,
        x_simulate_provider_failure: str | None = Header(default=None),
    ) -> StreamingResponse:
        client_host = request.client.host if request.client else "unknown"
        try:
            rate_limiter.check(client_host)
            clean_message = sanitize_input(payload.message)
        except RateLimitExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except InputValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        request_id = getattr(request.state, "request_id", "unknown")
        logger.info("observable_run_started", thread_id=payload.thread_id)
        return StreamingResponse(
            agent_service.stream_run(
                message=clean_message,
                user_id=payload.user_id,
                thread_id=payload.thread_id,
                request_id=request_id,
                chaos_header=x_simulate_provider_failure,
                max_budget_usd=payload.max_budget_usd,
            ),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    return app


app = create_app()
