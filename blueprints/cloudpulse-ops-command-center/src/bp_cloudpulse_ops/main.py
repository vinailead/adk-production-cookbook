"""FastAPI entrypoint for the Flagship CloudPulse Ops Command Center Blueprint (:8020)."""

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
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from bp_cloudpulse_ops.agent import CloudPulseOpsService


class AgentRunRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=8000)
    thread_id: str = Field(default="ops-thread-1", min_length=1, max_length=128)
    user_id: str = Field(default="ops-user", min_length=1, max_length=128)
    max_budget_usd: float | None = Field(default=None, gt=0.0, le=1.0)


class ApprovalDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(approve|reject)$")
    reviewer: str = Field(default="billing-ops@cloudpulse.io", min_length=2, max_length=128)


class FeedbackRequest(BaseModel):
    trace_id: str = Field(..., min_length=8, max_length=64)
    score: int = Field(..., ge=-1, le=1)
    comment: str = Field(default="", max_length=500)


class MemoryUpsertRequest(BaseModel):
    key: str = Field(..., min_length=1, max_length=64)
    value: str = Field(..., min_length=1, max_length=1000)


def create_app(
    settings: ResilienceSettings | None = None, *, db_path: str | None = None
) -> FastAPI:
    cfg = settings or ResilienceSettings()
    service_name = "blueprint-cloudpulse-ops"
    logger = configure_logging(service_name)
    metrics = MetricsRegistry(service_name)
    rate_limiter = InMemoryRateLimiter(
        max_requests=cfg.rate_limit_max_requests,
        window_seconds=cfg.rate_limit_window_seconds,
    )
    ops_service = CloudPulseOpsService(cfg, metrics, db_path=db_path)

    app = FastAPI(
        title="CloudPulse Ops — Autonomous Support & Billing Command Center",
        version="0.1.0",
        description="Flagship reference blueprint unifying all 10 Google ADK production cookbook pillars.",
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
            "blueprint": "cloudpulse-ops-command-center",
            "status": "running",
            "play_ui": "http://localhost:3000/blueprints/cloudpulse-ops-command-center/play",
            "endpoints": {
                "docs": "/docs",
                "ops_summary": "/ops/summary",
                "run_sse": "POST /agent/run",
                "approvals": "/approvals",
                "audit_log": "/audit-log",
                "traces": "/traces",
                "feedback": "POST /feedback",
                "memories": "/memories/{user_id}",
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
        summary = ops_service.ops_summary()
        return {
            "status": "ready" if summary["healthy_providers"] > 0 else "degraded",
            **summary,
        }

    @app.get("/ops/summary")
    async def ops_summary() -> dict[str, object]:
        return ops_service.ops_summary()

    @app.get("/providers")
    async def list_providers() -> dict[str, object]:
        return {"service": service_name, "provider_mode": cfg.provider_mode, "providers": ops_service.provider_health()}

    @app.delete("/threads/{thread_id}")
    async def delete_thread(thread_id: str, user_id: str = Query(default="ops-user")) -> dict[str, object]:
        deleted = await ops_service.delete_thread(user_id=user_id, thread_id=thread_id)
        return {"thread_id": thread_id, "user_id": user_id, "deleted": deleted}

    @app.get("/memories/{user_id}")
    async def list_memories(user_id: str) -> dict[str, object]:
        items = ops_service.memory_store.list_for_user(user_id)
        return {"user_id": user_id, "count": len(items), "memories": items}

    @app.post("/memories/{user_id}")
    async def upsert_memory(user_id: str, payload: MemoryUpsertRequest) -> dict[str, object]:
        return ops_service.memory_store.upsert(user_id=user_id, key=payload.key, value=sanitize_input(payload.value))

    @app.delete("/memories/{user_id}")
    async def delete_memories(user_id: str) -> dict[str, object]:
        return {"user_id": user_id, "deleted_count": ops_service.memory_store.delete_user(user_id)}

    @app.get("/traces")
    async def list_traces() -> dict[str, object]:
        return {"service": service_name, "traces": ops_service.trace_exporter.list_traces()}

    @app.get("/traces/{trace_id}")
    async def get_trace(trace_id: str) -> dict[str, object]:
        trace = ops_service.trace_exporter.get_trace(trace_id)
        if trace is None:
            raise HTTPException(status_code=404, detail="Trace not found.")
        return trace

    @app.post("/feedback")
    async def submit_feedback(payload: FeedbackRequest) -> dict[str, object]:
        if ops_service.trace_exporter.get_trace(payload.trace_id) is None:
            raise HTTPException(status_code=404, detail="Trace not found.")
        return {
            "recorded": True,
            "feedback": ops_service.trace_exporter.add_feedback(
                trace_id=payload.trace_id, score=payload.score, comment=payload.comment
            ),
        }

    @app.get("/approvals")
    async def list_approvals() -> dict[str, object]:
        return {"service": service_name, "approvals": ops_service.ledger.list_approvals()}

    @app.post("/approvals/{approval_id}")
    async def decide_approval(approval_id: str, payload: ApprovalDecisionRequest) -> dict[str, object]:
        try:
            rec = ops_service.ledger.decide(
                approval_id=approval_id, decision=payload.decision, reviewer=payload.reviewer
            )
            return rec.to_dict()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/audit-log")
    async def audit_log() -> dict[str, object]:
        return {"service": service_name, "events": ops_service.ledger.list_audit_log()}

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
        logger.info("blueprint_ops_run_started", user_id=payload.user_id, thread_id=payload.thread_id)
        return StreamingResponse(
            ops_service.stream_run(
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
