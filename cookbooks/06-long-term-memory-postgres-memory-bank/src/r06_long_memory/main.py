"""FastAPI entrypoint for Recipe 06 — Durable Customer Memory."""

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

from r06_long_memory.agent import LongTermMemoryService


class AgentRunRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=8000)
    thread_id: str = Field(default="demo-thread", min_length=1, max_length=128)
    user_id: str = Field(default="demo-user", min_length=1, max_length=128)
    max_budget_usd: float | None = Field(default=None, gt=0.0, le=1.0)


class MemoryUpsertRequest(BaseModel):
    key: str = Field(..., min_length=1, max_length=64)
    value: str = Field(..., min_length=1, max_length=1000)


def create_app(
    settings: ResilienceSettings | None = None, *, db_path: str | None = None
) -> FastAPI:
    cfg = settings or ResilienceSettings()
    service_name = "recipe-06-long-memory"
    logger = configure_logging(service_name)
    metrics = MetricsRegistry(service_name)
    rate_limiter = InMemoryRateLimiter(
        max_requests=cfg.rate_limit_max_requests,
        window_seconds=cfg.rate_limit_window_seconds,
    )
    agent_service = LongTermMemoryService(cfg, metrics, db_path=db_path)

    app = FastAPI(
        title="Recipe 06 — Durable Customer Memory",
        version="0.1.0",
        description="Cross-thread durable user memory scoped strictly by user_id.",
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestObservabilityMiddleware, metrics=metrics, service_name=service_name)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Request-ID", "X-Simulate-Provider-Failure"],
    )

    @app.get("/")
    async def root() -> dict[str, object]:
        return {
            "service": service_name,
            "recipe": "06-long-term-memory-postgres-memory-bank",
            "status": "running",
            "play_ui": "http://localhost:3000/recipes/long-term-memory-postgres-memory-bank/play",
            "endpoints": {
                "docs": "/docs",
                "run_sse": "POST /agent/run",
                "list_memories": "GET /memories/{user_id}",
                "upsert_memory": "POST /memories/{user_id}",
                "delete_memories": "DELETE /memories/{user_id}",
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

    @app.get("/memories/{user_id}")
    async def list_memories(user_id: str) -> dict[str, object]:
        items = agent_service.memory_store.list_for_user(user_id)
        return {"user_id": user_id, "count": len(items), "memories": items}

    @app.post("/memories/{user_id}")
    async def upsert_memory(user_id: str, payload: MemoryUpsertRequest) -> dict[str, object]:
        clean_val = sanitize_input(payload.value)
        return agent_service.memory_store.upsert(user_id=user_id, key=payload.key, value=clean_val)

    @app.delete("/memories/{user_id}")
    async def delete_memories(user_id: str) -> dict[str, object]:
        deleted = agent_service.memory_store.delete_user(user_id)
        return {"user_id": user_id, "deleted_count": deleted}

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
        logger.info("long_memory_run_started", user_id=payload.user_id)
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
