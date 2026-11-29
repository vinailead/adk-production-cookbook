"""Google ADK LlmAgent runner with streaming SSE and multi-provider failover."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncGenerator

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

SYSTEM_INSTRUCTION = (
    "You are CloudPulse Support Copilot, an enterprise B2B SaaS support and billing assistant. "
    "Answer concisely, accurately, and never fabricate SLA figures, invoice records, or refund approvals. "
    "If you do not have verified context for an account-specific detail, say so clearly."
)


class FoundationAgentService:
    """Encapsulates the Google ADK LlmAgent, Runner, and ResilientLlm router."""

    def __init__(self, settings: ResilienceSettings, metrics: MetricsRegistry) -> None:
        self.settings = settings
        self.metrics = metrics
        self.service_name = "recipe-01-foundation"
        self.router: ResilientLlm = build_resilient_model(
            settings, service_name=self.service_name, metrics=metrics
        )
        self.agent = LlmAgent(
            name="cloudpulse_foundation_copilot",
            model=self.router,
            instruction=SYSTEM_INSTRUCTION,
            description="Foundation CloudPulse support agent with multi-provider failover.",
        )
        self.session_service = InMemorySessionService()
        self.runner = Runner(
            agent=self.agent,
            app_name=self.service_name,
            session_service=self.session_service,
        )

    def provider_health(self) -> list[dict[str, object]]:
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
            {
                "phase": "accepted",
                "recipe": "01-foundation-resilient-adk",
                "provider_mode": self.settings.provider_mode,
                "request_id": request_id,
            },
        )

        # Fresh session per isolated turn (short-term multi-turn memory is introduced in Recipe 05)
        session_id = f"{thread_id}-{uuid.uuid4().hex[:8]}"
        await self.session_service.create_session(
            app_name=self.service_name, user_id=user_id, session_id=session_id
        )

        budget = BudgetGuard(limit_usd=max_budget_usd or self.settings.max_request_budget_usd)
        failover_queue: asyncio.Queue[ProviderFailoverEvent] = asyncio.Queue()
        run_ctx = RequestRunContext(
            budget_guard=budget,
            on_failover=failover_queue.put_nowait,
        )

        user_content = types.Content(role="user", parts=[types.Part(text=message)])
        yield sse_event("status", {"phase": "generating", "request_id": request_id})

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
                        yield sse_event("provider_failover", fe.to_dict())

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

            while not failover_queue.empty():
                fe = failover_queue.get_nowait()
                yield sse_event("provider_failover", fe.to_dict())

            yield sse_event("budget", budget.snapshot().to_dict())
            yield sse_event(
                "done",
                {
                    "request_id": request_id,
                    "provider_used": run_ctx.provider_used or "unknown",
                    "failover_occurred": len(run_ctx.failover_events) > 0,
                    "failovers": [e.to_dict() for e in run_ctx.failover_events],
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
            while not failover_queue.empty():
                fe = failover_queue.get_nowait()
                yield sse_event("provider_failover", fe.to_dict())
            yield sse_event(
                "error",
                {
                    "code": "providers_unavailable",
                    "message": "All configured LLM providers are currently unavailable. Please retry shortly.",
                    "request_id": request_id,
                },
            )
        except Exception:
            # Strict error privacy: never emit raw exception tracebacks or secrets to callers
            yield sse_event(
                "error",
                {
                    "code": "internal_error",
                    "message": "An unexpected internal error occurred while running the agent.",
                    "request_id": request_id,
                },
            )
