"""Google ADK Hybrid Grounding Agent (Static KB + Live Status Feed surviving failover)."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncGenerator
from contextvars import ContextVar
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
from google.adk.agents import LlmAgent
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from r02_knowledge.knowledge import CloudPulseKnowledgeStore

from r03_grounding.grounding import LiveGroundingStore

_REQUEST_SOURCES: ContextVar[list[dict[str, Any]] | None] = ContextVar(
    "r03_request_sources", default=None
)

SYSTEM_INSTRUCTION = (
    "You are CloudPulse Support & Billing Copilot with both static policy knowledge and live "
    "operational grounding. Call `check_live_cloudpulse_status` for real-time outages, regional "
    "degradation, or recent product/pricing releases, and call `search_cloudpulse_kb` for SLA, "
    "refund, billing, and security policies. For hybrid questions (e.g. outage + SLA credit), "
    "call BOTH tools and clearly separate live facts from static policy citations. "
    "If neither tool returns verified evidence, state explicitly that the answer is not_determinable."
)


class GroundingAgentService:
    """Combines Recipe 02's compiled KB with provider-agnostic live status grounding."""

    def __init__(
        self,
        settings: ResilienceSettings,
        metrics: MetricsRegistry,
        kb_store: CloudPulseKnowledgeStore | None = None,
        live_store: LiveGroundingStore | None = None,
    ) -> None:
        self.settings = settings
        self.metrics = metrics
        self.service_name = "recipe-03-grounding"
        self.kb_store = kb_store or CloudPulseKnowledgeStore()
        self.live_store = live_store or LiveGroundingStore()
        self.router: ResilientLlm = build_resilient_model(
            settings, service_name=self.service_name, metrics=metrics
        )

        def search_cloudpulse_kb(query: str, top_k: int = 3) -> dict[str, Any]:
            """Search curated CloudPulse static SLA, billing, refund, and security policies."""
            hits = self.kb_store.search(query, top_k=top_k)
            serialized = [h.to_dict() for h in hits]
            sink = _REQUEST_SOURCES.get()
            if sink is not None:
                sink.extend(serialized)
            return {
                "status": "found" if serialized else "not_determinable",
                "count": len(serialized),
                "citations": serialized,
            }

        def check_live_cloudpulse_status(query: str) -> dict[str, Any]:
            """Fetch live CloudPulse regional status incidents and recent product/billing updates."""
            result = self.live_store.query(query)
            sink = _REQUEST_SOURCES.get()
            if sink is not None:
                sink.extend(result.get("sources", []))
            return result

        self.agent = LlmAgent(
            name="cloudpulse_grounded_copilot",
            model=self.router,
            instruction=SYSTEM_INSTRUCTION,
            description="Hybrid static-KB + live-status grounded CloudPulse agent.",
            tools=[search_cloudpulse_kb, check_live_cloudpulse_status],
        )
        self.session_service = InMemorySessionService()
        self.runner = Runner(
            agent=self.agent,
            app_name=self.service_name,
            session_service=self.session_service,
        )

    def provider_health(self) -> list[dict[str, Any]]:
        return self.router.provider_health()

    @staticmethod
    def _classify_grounding_mode(sources: list[dict[str, Any]]) -> str:
        origins = {s.get("origin") for s in sources}
        has_static = "static_kb" in origins
        has_live = bool(origins & {"live_status", "live_updates"})
        if has_static and has_live:
            return "hybrid"
        if has_live:
            return "live_only"
        if has_static:
            return "static_kb_only"
        return "not_determinable"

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
            {
                "phase": "accepted",
                "recipe": "03-grounding-live-status",
                "provider_mode": self.settings.provider_mode,
                "request_id": request_id,
            },
        )

        session_id = f"{thread_id}-{uuid.uuid4().hex[:8]}"
        await self.session_service.create_session(
            app_name=self.service_name, user_id=user_id, session_id=session_id
        )

        budget = BudgetGuard(limit_usd=max_budget_usd or self.settings.max_request_budget_usd)
        failover_queue: asyncio.Queue[ProviderFailoverEvent] = asyncio.Queue()
        run_ctx = RequestRunContext(
            budget_guard=budget, on_failover=failover_queue.put_nowait
        )
        collected_sources: list[dict[str, Any]] = []
        sources_emitted = False

        user_content = types.Content(role="user", parts=[types.Part(text=message)])
        yield sse_event("status", {"phase": "grounding", "request_id": request_id})

        streamed_any_partial = False
        final_text = ""
        src_token = _REQUEST_SOURCES.set(collected_sources)

        try:
            chaos_val = chaos_header if self.settings.enable_chaos_headers else None
            with ChaosContext(chaos_val), RunContextScope(run_ctx):
                async for event in self.runner.run_async(
                    user_id=user_id,
                    session_id=session_id,
                    new_message=user_content,
                    run_config=RunConfig(streaming_mode=StreamingMode.SSE),
                ):
                    while not failover_queue.empty():
                        yield sse_event(
                            "provider_failover", failover_queue.get_nowait().to_dict()
                        )

                    if collected_sources and not sources_emitted:
                        sources_emitted = True
                        yield sse_event(
                            "sources",
                            {
                                "grounding_mode": self._classify_grounding_mode(collected_sources),
                                "citations": collected_sources,
                            },
                        )
                        yield sse_event(
                            "status", {"phase": "generating", "request_id": request_id}
                        )

                    if not event.content or not event.content.parts:
                        continue
                    text_parts = [
                        p.text for p in event.content.parts if getattr(p, "text", None)
                    ]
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

            grounding_mode = self._classify_grounding_mode(collected_sources)
            if not sources_emitted:
                yield sse_event(
                    "sources",
                    {"grounding_mode": grounding_mode, "citations": []},
                )

            while not failover_queue.empty():
                yield sse_event("provider_failover", failover_queue.get_nowait().to_dict())

            yield sse_event("budget", budget.snapshot().to_dict())
            yield sse_event(
                "done",
                {
                    "request_id": request_id,
                    "provider_used": run_ctx.provider_used or "unknown",
                    "failover_occurred": len(run_ctx.failover_events) > 0,
                    "grounding_mode": grounding_mode,
                    "citation_count": len(collected_sources),
                    "final_chars": len(final_text),
                },
            )
        except BudgetExceededError:
            yield sse_event("budget", budget.snapshot().to_dict())
            yield sse_event(
                "error",
                {
                    "code": "budget_exceeded",
                    "message": "Request stopped because the configured USD spend cap was reached.",
                    "request_id": request_id,
                },
            )
        except NonRetriableProviderError:
            yield sse_event(
                "error",
                {
                    "code": "invalid_provider_request",
                    "message": "The upstream model rejected the request schema; failover was skipped.",
                    "request_id": request_id,
                },
            )
        except AllProvidersExhaustedError:
            yield sse_event(
                "error",
                {
                    "code": "providers_unavailable",
                    "message": "All configured LLM providers are currently unavailable.",
                    "request_id": request_id,
                },
            )
        except Exception:
            yield sse_event(
                "error",
                {
                    "code": "internal_error",
                    "message": "An unexpected internal error occurred while running the grounding agent.",
                    "request_id": request_id,
                },
            )
        finally:
            _REQUEST_SOURCES.reset(src_token)
