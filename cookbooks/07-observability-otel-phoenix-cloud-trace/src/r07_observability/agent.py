"""Observable Google ADK Agent emitting correlated OpenTelemetry span trees."""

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

from r07_observability.tracing import build_tracer, redact_span_value

_REQUEST_CITATIONS: ContextVar[list[dict[str, Any]] | None] = ContextVar(
    "r07_request_citations", default=None
)


class ObservableAgentService:
    """Instruments every agent turn, KB lookup, and failover with OpenTelemetry spans."""

    def __init__(self, settings: ResilienceSettings, metrics: MetricsRegistry) -> None:
        self.settings = settings
        self.metrics = metrics
        self.service_name = "recipe-07-observability"
        self.kb_store = CloudPulseKnowledgeStore()
        self.tracer_provider, self.trace_exporter = build_tracer(self.service_name)
        self.tracer = self.tracer_provider.get_tracer(self.service_name)
        self.router: ResilientLlm = build_resilient_model(
            settings, service_name=self.service_name, metrics=metrics
        )

        def search_cloudpulse_kb(query: str, top_k: int = 3) -> dict[str, Any]:
            """Search CloudPulse policy KB under an OpenTelemetry child span."""
            with self.tracer.start_as_current_span("tool.search_cloudpulse_kb") as span:
                span.set_attribute("kb.query_preview", redact_span_value(query))
                hits = self.kb_store.search(query, top_k=top_k)
                serialized = [h.to_dict() for h in hits]
                span.set_attribute("kb.hit_count", len(serialized))
                sink = _REQUEST_CITATIONS.get()
                if sink is not None:
                    sink.extend(serialized)
                return {
                    "status": "found" if serialized else "not_determinable",
                    "citations": serialized,
                }

        self.agent = LlmAgent(
            name="cloudpulse_observable_copilot",
            model=self.router,
            instruction="Use search_cloudpulse_kb to answer CloudPulse billing and policy questions accurately.",
            tools=[search_cloudpulse_kb],
        )
        self.session_service = InMemorySessionService()
        self.runner = Runner(
            agent=self.agent,
            app_name=self.service_name,
            session_service=self.session_service,
        )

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
        with self.tracer.start_as_current_span("agent.run") as root_span:
            trace_id = f"{root_span.get_span_context().trace_id:032x}"
            root_span.set_attribute("request.id", request_id)
            root_span.set_attribute("user.id", user_id)
            root_span.set_attribute("thread.id", thread_id)
            root_span.set_attribute("input.preview", redact_span_value(message))

            yield sse_event(
                "status",
                {
                    "phase": "tracing_started",
                    "recipe": "07-observability-otel-phoenix-cloud-trace",
                    "trace_id": trace_id,
                    "request_id": request_id,
                },
            )

            session_id = f"{thread_id}-{uuid.uuid4().hex[:6]}"
            await self.session_service.create_session(
                app_name=self.service_name, user_id=user_id, session_id=session_id
            )

            budget = BudgetGuard(limit_usd=max_budget_usd or self.settings.max_request_budget_usd)
            failover_queue: asyncio.Queue[ProviderFailoverEvent] = asyncio.Queue()
            run_ctx = RequestRunContext(budget_guard=budget, on_failover=failover_queue.put_nowait)
            collected_citations: list[dict[str, Any]] = []
            cit_token = _REQUEST_CITATIONS.set(collected_citations)

            user_content = types.Content(role="user", parts=[types.Part(text=message)])
            streamed_any_partial = False
            final_text = ""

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
                            fe = failover_queue.get_nowait()
                            with self.tracer.start_as_current_span("llm.provider_failover") as fspan:
                                fspan.set_attribute("failover.from", fe.from_provider)
                                fspan.set_attribute("failover.to", fe.to_provider)
                                fspan.set_attribute("failover.reason", fe.reason)
                            yield sse_event("provider_failover", fe.to_dict())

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

                snap = budget.snapshot()
                root_span.set_attribute("llm.provider_used", run_ctx.provider_used or "unknown")
                root_span.set_attribute("llm.failover_count", len(run_ctx.failover_events))
                root_span.set_attribute("llm.spent_usd", snap.spent_usd)

                if collected_citations:
                    yield sse_event("sources", {"grounding_status": "grounded", "citations": collected_citations})
                yield sse_event("budget", snap.to_dict())
                yield sse_event(
                    "done",
                    {
                        "request_id": request_id,
                        "trace_id": trace_id,
                        "provider_used": run_ctx.provider_used or "unknown",
                        "failover_occurred": len(run_ctx.failover_events) > 0,
                        "citation_count": len(collected_citations),
                        "final_chars": len(final_text),
                    },
                )
            except BudgetExceededError:
                root_span.set_attribute("error.code", "budget_exceeded")
                yield sse_event("budget", budget.snapshot().to_dict())
                yield sse_event("error", {"code": "budget_exceeded", "message": "Spend cap reached.", "trace_id": trace_id, "request_id": request_id})
            except NonRetriableProviderError:
                root_span.set_attribute("error.code", "invalid_provider_request")
                yield sse_event("error", {"code": "invalid_provider_request", "message": "Upstream rejected schema.", "trace_id": trace_id, "request_id": request_id})
            except AllProvidersExhaustedError:
                root_span.set_attribute("error.code", "providers_unavailable")
                yield sse_event("error", {"code": "providers_unavailable", "message": "All providers unavailable.", "trace_id": trace_id, "request_id": request_id})
            except Exception:
                root_span.set_attribute("error.code", "internal_error")
                yield sse_event("error", {"code": "internal_error", "message": "Internal tracing error.", "trace_id": trace_id, "request_id": request_id})
            finally:
                _REQUEST_CITATIONS.reset(cit_token)
