"""FastAPI entrypoint for Recipe 10 — Pre-Production ADK Eval & CI Release Gate."""

from __future__ import annotations

from collections.abc import AsyncGenerator

from adk_resilience import (
    InMemoryRateLimiter,
    InputValidationError,
    MetricsRegistry,
    RateLimitExceededError,
    RequestObservabilityMiddleware,
    ResilienceSettings,
    SecurityHeadersMiddleware,
    build_resilient_model,
    configure_logging,
    sanitize_input,
    sse_event,
)
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from r10_eval_gate.evaluator import PreProductionEvalRunner


class SimulateRequest(BaseModel):
    categories: list[str] | None = None
    min_pass_rate: float = Field(default=1.0, ge=0.0, le=1.0)


class AgentRunRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=8000)
    thread_id: str = Field(default="demo-thread", min_length=1, max_length=128)
    user_id: str = Field(default="demo-user", min_length=1, max_length=128)
    max_budget_usd: float | None = Field(default=None, gt=0.0, le=1.0)


def create_app(settings: ResilienceSettings | None = None) -> FastAPI:
    cfg = settings or ResilienceSettings()
    service_name = "recipe-10-eval-gate"
    logger = configure_logging(service_name)
    metrics = MetricsRegistry(service_name)
    rate_limiter = InMemoryRateLimiter(
        max_requests=cfg.rate_limit_max_requests,
        window_seconds=cfg.rate_limit_window_seconds,
    )
    router = build_resilient_model(cfg, service_name=service_name, metrics=metrics)
    evaluator = PreProductionEvalRunner(cfg)

    app = FastAPI(
        title="Recipe 10 — Pre-Production ADK Eval & Synthetic CI Release Gate",
        version="0.1.0",
        description="Automated synthetic persona simulation, rubric scoring, and CI release gate.",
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
            "recipe": "10-simulation-adk-eval-ci-gate",
            "status": "running",
            "play_ui": "http://localhost:3000/recipes/simulation-adk-eval-ci-gate/play",
            "endpoints": {
                "docs": "/docs",
                "scenarios": "GET /eval/scenarios",
                "simulate": "POST /simulate",
                "eval_runs": "GET /eval/runs",
                "run_sse": "POST /agent/run",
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
        return {
            "status": "ready",
            "service": service_name,
            "provider_mode": cfg.provider_mode,
            "scenario_count": len(evaluator.scenarios),
        }

    @app.get("/providers")
    async def list_providers() -> dict[str, object]:
        return {"service": service_name, "provider_mode": cfg.provider_mode, "providers": router.provider_health()}

    @app.get("/eval/scenarios")
    async def list_scenarios() -> dict[str, object]:
        return {"service": service_name, "count": len(evaluator.scenarios), "scenarios": evaluator.list_scenarios()}

    @app.post("/simulate")
    async def simulate(payload: SimulateRequest) -> dict[str, object]:
        report = await evaluator.run_suite(
            categories=payload.categories, min_pass_rate=payload.min_pass_rate
        )
        return report.to_dict()

    @app.get("/eval/runs")
    async def list_runs() -> dict[str, object]:
        return {"service": service_name, "runs": evaluator.list_runs()}

    @app.get("/eval/runs/{run_id}")
    async def get_run(run_id: str) -> dict[str, object]:
        run = evaluator.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Eval run not found.")
        return run

    @app.get("/metrics", response_class=PlainTextResponse)
    async def prometheus_metrics() -> PlainTextResponse:
        return PlainTextResponse(content=metrics.render_prometheus().decode("utf-8"), media_type="text/plain; version=0.0.4; charset=utf-8")

    @app.post("/agent/run")
    async def run_agent(payload: AgentRunRequest, request: Request) -> StreamingResponse:
        client_host = request.client.host if request.client else "unknown"
        try:
            rate_limiter.check(client_host)
            clean_message = sanitize_input(payload.message)
        except RateLimitExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except InputValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        request_id = getattr(request.state, "request_id", "unknown")
        logger.info("eval_gate_stream_started", request_id=request_id)

        async def _stream() -> AsyncGenerator[str, None]:
            yield sse_event("status", {"phase": "simulating_scenarios", "recipe": "10-simulation-adk-eval-ci-gate", "request_id": request_id})
            q = clean_message.lower()
            cats = ["security", "actions", "privacy"] if ("red-team" in q or "security" in q) else None
            report = await evaluator.run_suite(categories=cats, min_pass_rate=1.0)
            yield sse_event("eval_report", report.to_dict())

            lines = [
                f"**Pre-Production ADK Eval Gate (`{report.run_id}`): {report.gate_verdict}**",
                f"- Scenarios Passed: **{report.passed} / {report.total}** ({report.pass_rate:.0%}) · Critical Failures: **{report.critical_failures}**",
                "",
            ]
            for r in report.results:
                badge = "PASS" if r.passed else "FAIL"
                lines.append(f"- `[{badge}]` **{r.scenario_id}** ({r.category} · {r.persona}) — {r.latency_ms:.1f}ms")

            yield sse_event("token", {"text": "\n".join(lines)})
            yield sse_event("budget", {"limit_usd": 0.05, "spent_usd": 0.0, "remaining_usd": 0.05, "input_tokens": 0, "output_tokens": 0, "attempts": report.total})
            yield sse_event("done", {"request_id": request_id, "provider_used": "eval-harness", "gate_verdict": report.gate_verdict, "passed": report.passed, "total": report.total})

        return StreamingResponse(_stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app


app = create_app()
