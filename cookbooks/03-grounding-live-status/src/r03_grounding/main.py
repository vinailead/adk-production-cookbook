"""FastAPI entrypoint for Recipe 03 — Live Status & Web Grounding Across Failover."""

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

from r03_grounding.agent import GroundingAgentService
from r03_grounding.schemas import AgentRunRequest


def create_app(settings: ResilienceSettings | None = None) -> FastAPI:
    cfg = settings or ResilienceSettings()
    service_name = "recipe-03-grounding"
    logger = configure_logging(service_name)
    metrics = MetricsRegistry(service_name)
    rate_limiter = InMemoryRateLimiter(
        max_requests=cfg.rate_limit_max_requests,
        window_seconds=cfg.rate_limit_window_seconds,
    )
    agent_service = GroundingAgentService(cfg, metrics)

    app = FastAPI(
        title="Recipe 03 — Live Status & Web Grounding Across Failover",
        version="0.1.0",
        description="Hybrid static KB + provider-agnostic live grounding surviving cross-provider failover on Google ADK.",
    )
    app.state.agent_service = agent_service
    app.state.metrics = metrics
    app.state.settings = cfg

    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        RequestObservabilityMiddleware, metrics=metrics, service_name=service_name
    )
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
            "recipe": "03-grounding-live-status",
            "status": "running",
            "play_ui": "http://localhost:3000/recipes/grounding-live-status/play",
            "endpoints": {
                "docs": "/docs",
                "run_sse": "POST /agent/run",
                "live_status": "/grounding/status",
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
        return {
            "status": "ready" if healthy else "degraded",
            "service": service_name,
            "provider_mode": cfg.provider_mode,
            "indexed_documents": len(agent_service.kb_store.documents),
            "live_feed_version": agent_service.live_store.feed_version,
            "healthy_providers": sum(1 for p in providers if p["state"] == "closed"),
        }

    @app.get("/providers")
    async def list_providers() -> dict[str, object]:
        return {
            "service": service_name,
            "provider_mode": cfg.provider_mode,
            "chaos_enabled": cfg.enable_chaos_headers,
            "providers": agent_service.provider_health(),
        }

    @app.get("/grounding/status")
    async def get_live_status_feed() -> dict[str, object]:
        return agent_service.live_store.snapshot()

    @app.get("/metrics", response_class=PlainTextResponse)
    async def prometheus_metrics() -> PlainTextResponse:
        return PlainTextResponse(
            content=metrics.render_prometheus().decode("utf-8"),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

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
        logger.info("grounding_agent_run_started", thread_id=payload.thread_id)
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
