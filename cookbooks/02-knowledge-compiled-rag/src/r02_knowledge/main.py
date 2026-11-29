"""FastAPI entrypoint for Recipe 02 — Domain Knowledge & Typed Citations."""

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

from r02_knowledge.agent import KnowledgeAgentService
from r02_knowledge.schemas import AgentRunRequest


def create_app(settings: ResilienceSettings | None = None) -> FastAPI:
    cfg = settings or ResilienceSettings()
    service_name = "recipe-02-knowledge"
    logger = configure_logging(service_name)
    metrics = MetricsRegistry(service_name)
    rate_limiter = InMemoryRateLimiter(
        max_requests=cfg.rate_limit_max_requests,
        window_seconds=cfg.rate_limit_window_seconds,
    )
    agent_service = KnowledgeAgentService(cfg, metrics)

    app = FastAPI(
        title="Recipe 02 — Domain Knowledge & Typed Citations",
        version="0.1.0",
        description="Compiled hybrid KB retrieval with typed citations and not_determinable refusals on Google ADK.",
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
            "recipe": "02-knowledge-compiled-rag",
            "status": "running",
            "play_ui": "http://localhost:3000/recipes/knowledge-compiled-rag/play",
            "endpoints": {
                "docs": "/docs",
                "run_sse": "POST /agent/run",
                "knowledge_docs": "/knowledge/docs",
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
        docs_count = len(agent_service.kb_store.documents)
        healthy = any(p["state"] == "closed" for p in providers) and docs_count > 0
        return {
            "status": "ready" if healthy else "degraded",
            "service": service_name,
            "provider_mode": cfg.provider_mode,
            "indexed_documents": docs_count,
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

    @app.get("/knowledge/docs")
    async def list_knowledge_docs() -> dict[str, object]:
        return {
            "service": service_name,
            "documents": agent_service.kb_store.list_metadata(),
        }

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
        logger.info("knowledge_agent_run_started", thread_id=payload.thread_id)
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
