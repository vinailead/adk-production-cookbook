"""Deterministic code-first routing + ADK ParallelAgent & SequentialAgent orchestration."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncGenerator
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

from adk_resilience import (
    AllProvidersExhaustedError,
    BudgetExceededError,
    BudgetGuard,
    ChaosContext,
    MetricsRegistry,
    NonRetriableProviderError,
    ProviderFailoverEvent,
    RequestRunContext,
    ResilienceSettings,
    ResilientLlm,
    RunContextScope,
    build_resilient_model,
    sse_event,
)
from google.adk.agents import LlmAgent, ParallelAgent, SequentialAgent
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from r02_knowledge.knowledge import CloudPulseKnowledgeStore
from r03_grounding.grounding import LiveGroundingStore

_REQUEST_SOURCES: ContextVar[list[dict[str, Any]] | None] = ContextVar(
    "r04_request_sources", default=None
)

_LIVE_KEYWORDS = (
    "status",
    "outage",
    "degraded",
    "incident",
    "down",
    "right now",
    "today",
    "latest",
    "release",
    "us-east",
    "eu-west",
)
_POLICY_KEYWORDS = (
    "sla",
    "credit",
    "refund",
    "overage",
    "policy",
    "tier",
    "rate",
    "soc2",
    "sso",
    "hipaa",
    "price",
    "pricing",
    "plan",
    "invoice",
)


@dataclass(frozen=True)
class RouteDecision:
    route: str  # "direct_policy" | "direct_status" | "deliberate_parallel"
    agents_invoked: list[str]
    token_cap: int
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "route": self.route,
            "agents_invoked": self.agents_invoked,
            "token_cap": self.token_cap,
            "reason": self.reason,
        }


def classify_route(message: str) -> RouteDecision:
    """Deterministic code-first router: code decides the execution graph, models explain."""
    q = message.lower()
    wants_live = any(k in q for k in _LIVE_KEYWORDS)
    wants_policy = any(k in q for k in _POLICY_KEYWORDS)

    if wants_live and wants_policy:
        return RouteDecision(
            route="deliberate_parallel",
            agents_invoked=["policy_specialist", "status_specialist", "synthesizer_agent"],
            token_cap=512,
            reason="Compound query requires both live incident grounding and static policy lookup.",
        )
    if wants_live:
        return RouteDecision(
            route="direct_status",
            agents_invoked=["status_specialist"],
            token_cap=256,
            reason="Live operational query routed directly to status specialist (skips KB vector scan).",
        )
    return RouteDecision(
        route="direct_policy",
        agents_invoked=["policy_specialist"],
        token_cap=256,
        reason="Static policy query routed directly to KB specialist (skips live status feed).",
    )


class OrchestratedAgentService:
    """Routes requests across single-specialist LlmAgents and a Parallel->Sequential ADK pipeline."""

    def __init__(self, settings: ResilienceSettings, metrics: MetricsRegistry) -> None:
        self.settings = settings
        self.metrics = metrics
        self.service_name = "recipe-04-orchestration"
        self.kb_store = CloudPulseKnowledgeStore()
        self.live_store = LiveGroundingStore()
        self.router: ResilientLlm = build_resilient_model(
            settings, service_name=self.service_name, metrics=metrics
        )

        def search_cloudpulse_kb(query: str, top_k: int = 3) -> dict[str, Any]:
            """Search curated CloudPulse SLA, billing, refund, and security policies."""
            hits = self.kb_store.search(query, top_k=top_k)
            serialized = [h.to_dict() for h in hits]
            sink = _REQUEST_SOURCES.get()
            if sink is not None:
                sink.extend(serialized)
            return {"status": "found" if serialized else "not_determinable", "citations": serialized}

        def check_live_cloudpulse_status(query: str) -> dict[str, Any]:
            """Query live CloudPulse incident status and product updates."""
            result = self.live_store.query(query)
            sink = _REQUEST_SOURCES.get()
            if sink is not None:
                sink.extend(result.get("sources", []))
            return result

        # Direct specialists (single hop, low TTFT)
        self.direct_policy_agent = LlmAgent(
            name="policy_specialist",
            model=self.router,
            instruction="Answer strictly from search_cloudpulse_kb citations.",
            tools=[search_cloudpulse_kb],
            generate_content_config=types.GenerateContentConfig(max_output_tokens=256),
        )
        self.direct_status_agent = LlmAgent(
            name="status_specialist",
            model=self.router,
            instruction="Answer strictly from check_live_cloudpulse_status findings.",
            tools=[check_live_cloudpulse_status],
            generate_content_config=types.GenerateContentConfig(max_output_tokens=256),
        )

        # Deliberate compound pipeline: ParallelAgent -> SequentialAgent synthesizer
        parallel_gather = ParallelAgent(
            name="parallel_specialists",
            sub_agents=[
                LlmAgent(
                    name="parallel_policy_specialist",
                    model=self.router,
                    instruction="Retrieve relevant CloudPulse policy citations via search_cloudpulse_kb.",
                    tools=[search_cloudpulse_kb],
                    output_key="policy_findings",
                    generate_content_config=types.GenerateContentConfig(max_output_tokens=256),
                ),
                LlmAgent(
                    name="parallel_status_specialist",
                    model=self.router,
                    instruction="Retrieve current regional status via check_live_cloudpulse_status.",
                    tools=[check_live_cloudpulse_status],
                    output_key="status_findings",
                    generate_content_config=types.GenerateContentConfig(max_output_tokens=256),
                ),
            ],
        )
        synthesizer = LlmAgent(
            name="synthesizer_agent",
            model=self.router,
            instruction=(
                "SYNTHESIZE_SPECIALISTS: Combine the parallel specialist findings into one concise "
                "CloudPulse customer response.\nFINDINGS_BEGIN\n"
                "Live Status:\n{status_findings}\n\nPolicy:\n{policy_findings}"
            ),
            generate_content_config=types.GenerateContentConfig(max_output_tokens=512),
        )
        self.deliberate_pipeline = SequentialAgent(
            name="deliberate_parallel_pipeline",
            sub_agents=[parallel_gather, synthesizer],
        )

        self.session_service = InMemorySessionService()
        self._runners = {
            "direct_policy": Runner(
                agent=self.direct_policy_agent,
                app_name=self.service_name,
                session_service=self.session_service,
            ),
            "direct_status": Runner(
                agent=self.direct_status_agent,
                app_name=self.service_name,
                session_service=self.session_service,
            ),
            "deliberate_parallel": Runner(
                agent=self.deliberate_pipeline,
                app_name=self.service_name,
                session_service=self.session_service,
            ),
        }

    def provider_health(self) -> list[dict[str, Any]]:
        return self.router.provider_health()

    async def stream_run(
        self,
        *,
        message: str,
        user_id: str,
        thread_id: str,
        request_id: str,
        chaos_header: str | None = None,
        max_budget_usd: float | None = None,
    ) -> AsyncGenerator[str, None]:
        yield sse_event(
            "status",
            {"phase": "routing", "recipe": "04-orchestration-adk-workflows", "request_id": request_id},
        )
        decision = classify_route(message)
        yield sse_event("route", decision.to_dict())

        session_id = f"{thread_id}-{uuid.uuid4().hex[:8]}"
        await self.session_service.create_session(
            app_name=self.service_name, user_id=user_id, session_id=session_id
        )

        budget = BudgetGuard(limit_usd=max_budget_usd or self.settings.max_request_budget_usd)
        failover_queue: asyncio.Queue[ProviderFailoverEvent] = asyncio.Queue()
        run_ctx = RequestRunContext(budget_guard=budget, on_failover=failover_queue.put_nowait)
        collected_sources: list[dict[str, Any]] = []
        src_token = _REQUEST_SOURCES.set(collected_sources)
        runner = self._runners[decision.route]

        user_content = types.Content(role="user", parts=[types.Part(text=message)])
        yield sse_event("status", {"phase": f"executing:{decision.route}", "request_id": request_id})

        final_author = (
            "synthesizer_agent"
            if decision.route == "deliberate_parallel"
            else decision.agents_invoked[-1]
        )
        streamed_any_partial = False
        final_text = ""

        try:
            chaos_val = chaos_header if self.settings.enable_chaos_headers else None
            with ChaosContext(chaos_val), RunContextScope(run_ctx):
                async for event in runner.run_async(
                    user_id=user_id,
                    session_id=session_id,
                    new_message=user_content,
                    run_config=RunConfig(streaming_mode=StreamingMode.SSE),
                ):
                    while not failover_queue.empty():
                        yield sse_event("provider_failover", failover_queue.get_nowait().to_dict())

                    # For deliberate_parallel, only stream tokens from the final synthesizer_agent
                    if getattr(event, "author", None) != final_author:
                        continue
                    if not event.content or not event.content.parts:
                        continue
                    text_parts = [p.text for p in event.content.parts if getattr(p, "text", None)]
                    if not text_parts:
                        continue
                    chunk = "".join(text_parts)
                    if getattr(event, "partial", False):
                        streamed_any_partial = True
                        yield sse_event("token", {"text": chunk})
                    else:
                        final_text = chunk
                        if not streamed_any_partial:
                            yield sse_event("token", {"text": chunk})

            if collected_sources:
                yield sse_event("sources", {"grounding_mode": decision.route, "citations": collected_sources})
            yield sse_event("budget", budget.snapshot().to_dict())
            yield sse_event(
                "done",
                {
                    "request_id": request_id,
                    "route": decision.route,
                    "agents_invoked": decision.agents_invoked,
                    "provider_used": run_ctx.provider_used or "unknown",
                    "failover_occurred": len(run_ctx.failover_events) > 0,
                    "citation_count": len(collected_sources),
                    "final_chars": len(final_text),
                },
            )
        except BudgetExceededError:
            yield sse_event("budget", budget.snapshot().to_dict())
            yield sse_event("error", {"code": "budget_exceeded", "message": "Spend cap reached.", "request_id": request_id})
        except NonRetriableProviderError:
            yield sse_event("error", {"code": "invalid_provider_request", "message": "Upstream rejected schema.", "request_id": request_id})
        except AllProvidersExhaustedError:
            yield sse_event("error", {"code": "providers_unavailable", "message": "All providers unavailable.", "request_id": request_id})
        except Exception:
            yield sse_event("error", {"code": "internal_error", "message": "Internal orchestration error.", "request_id": request_id})
        finally:
            _REQUEST_SOURCES.reset(src_token)
