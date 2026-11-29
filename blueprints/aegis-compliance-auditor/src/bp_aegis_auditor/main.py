"""FastAPI entrypoint for Blueprint 02 — Aegis Dual-Runtime Compliance Auditor (:8021)."""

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

from bp_aegis_auditor.benchmark import run_four_stage_benchmark
from bp_aegis_auditor.runtimes import AegisDualRuntimeService
from bp_aegis_auditor.stages import ALL_STAGES


class AgentRunRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=8000)
    stage: str = Field(default="04_production", pattern="^(01_prototype|02_grounded|03_optimized|04_production)$")
    runtime: str = Field(default="google-adk", pattern="^(google-adk|langgraph)$")
    thread_id: str = Field(default="audit-thread-1", min_length=1, max_length=128)
    user_id: str = Field(default="compliance-lead", min_length=1, max_length=128)
    max_budget_usd: float | None = Field(default=None, gt=0.0, le=1.0)


class BenchmarkRequest(BaseModel):
    runtime: str = Field(default="google-adk", pattern="^(google-adk|langgraph)$")


class ApprovalDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(approve|reject)$")
    reviewer: str = Field(default="ciso@enterprise.io", min_length=2, max_length=128)


class FeedbackRequest(BaseModel):
    trace_id: str = Field(..., min_length=8, max_length=64)
    score: int = Field(..., ge=-1, le=1)
    comment: str = Field(default="", max_length=500)


def create_app(settings: ResilienceSettings | None = None) -> FastAPI:
    cfg = settings or ResilienceSettings()
    service_name = "blueprint-aegis-auditor"
    logger = configure_logging(service_name)
    metrics = MetricsRegistry(service_name)
    rate_limiter = InMemoryRateLimiter(
        max_requests=cfg.rate_limit_max_requests,
        window_seconds=cfg.rate_limit_window_seconds,
    )
    aegis = AegisDualRuntimeService(cfg, metrics)

    app = FastAPI(
        title="Aegis — Dual-Runtime Regulatory Compliance Auditor (Prototype → Production)",
        version="0.1.0",
        description="4 forkable maturity stages across BOTH Google ADK and LangGraph with compiled SOP/regulatory RAG, reliability-filtered live grounding, guardrails, Jira MCP approvals, and simulation benchmarking.",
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
            "blueprint": "aegis-compliance-auditor",
            "status": "running",
            "runtimes": ["google-adk", "langgraph"],
            "stages": [s.stage_id for s in ALL_STAGES],
            "play_ui": "http://localhost:3000/blueprints/aegis-compliance-auditor/play",
            "endpoints": {
                "docs": "/docs",
                "stages": "/stages",
                "sops": "/sops",
                "frameworks": "/frameworks",
                "run_sse": "POST /agent/run",
                "benchmark_stages": "POST /benchmark/stages",
                "approvals": "/approvals",
                "audit_log": "/audit-log",
                "traces": "/traces",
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
        providers = aegis.provider_health()
        healthy = any(p["state"] == "closed" for p in providers)
        return {
            "status": "ready" if healthy else "degraded",
            "service": service_name,
            "provider_mode": cfg.provider_mode,
            "sop_count": len(aegis.kb_adapter.sops),
            "framework_clause_count": len(aegis.kb_adapter.clauses),
            "runtimes": ["google-adk", "langgraph"],
        }

    @app.get("/providers")
    async def list_providers() -> dict[str, object]:
        return {"service": service_name, "provider_mode": cfg.provider_mode, "providers": aegis.provider_health()}

    @app.get("/stages")
    async def list_stages() -> dict[str, object]:
        return {"service": service_name, "runtimes": ["google-adk", "langgraph"], "stages": [s.to_dict() for s in ALL_STAGES]}

    @app.get("/sops")
    async def list_sops() -> dict[str, object]:
        return {"count": len(aegis.kb_adapter.sops), "sops": aegis.kb_adapter.sops}

    @app.get("/frameworks")
    async def list_frameworks() -> dict[str, object]:
        return {"count": len(aegis.kb_adapter.clauses), "clauses": aegis.kb_adapter.clauses}

    @app.get("/traces")
    async def list_traces() -> dict[str, object]:
        return {"service": service_name, "traces": aegis.trace_exporter.list_traces()}

    @app.get("/traces/{trace_id}")
    async def get_trace(trace_id: str) -> dict[str, object]:
        trace = aegis.trace_exporter.get_trace(trace_id)
        if trace is None:
            raise HTTPException(status_code=404, detail="Trace not found.")
        return trace

    @app.post("/feedback")
    async def submit_feedback(payload: FeedbackRequest) -> dict[str, object]:
        if aegis.trace_exporter.get_trace(payload.trace_id) is None:
            raise HTTPException(status_code=404, detail="Trace not found.")
        return {
            "recorded": True,
            "feedback": aegis.trace_exporter.add_feedback(
                trace_id=payload.trace_id, score=payload.score, comment=payload.comment
            ),
        }

    @app.get("/approvals")
    async def list_approvals() -> dict[str, object]:
        return {"service": service_name, "approvals": aegis.mcp_ledger.list_approvals()}

    @app.post("/approvals/{approval_id}")
    async def decide_approval(approval_id: str, payload: ApprovalDecisionRequest) -> dict[str, object]:
        try:
            rec = aegis.mcp_ledger.decide(
                approval_id=approval_id, decision=payload.decision, reviewer=payload.reviewer
            )
            return rec.to_dict()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/audit-log")
    async def audit_log() -> dict[str, object]:
        return {"service": service_name, "events": aegis.mcp_ledger.list_audit_log()}

    @app.post("/benchmark/stages")
    async def benchmark_stages(payload: BenchmarkRequest) -> dict[str, object]:
        return await run_four_stage_benchmark(aegis, runtime=payload.runtime)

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
        logger.info("aegis_run_started", stage=payload.stage, runtime=payload.runtime)
        return StreamingResponse(
            aegis.stream_run(
                message=clean_message,
                stage=payload.stage,
                runtime=payload.runtime,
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
