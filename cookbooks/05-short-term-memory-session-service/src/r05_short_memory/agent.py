"""ADK SessionService multi-turn thread memory with typed session.state tracking."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncGenerator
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

_SEAT_RE = re.compile(r"(\d+)\s+seats?", re.IGNORECASE)


def _extract_thread_hints(message: str, current_state: dict[str, Any]) -> dict[str, Any]:
    """Deterministically update structured thread state from user utterances."""
    updated = dict(current_state)
    q = message.lower()
    if "enterprise" in q:
        updated["workspace_tier"] = "Enterprise"
    elif "pro" in q:
        updated["workspace_tier"] = "Pro"
    elif "starter" in q:
        updated["workspace_tier"] = "Starter"

    m = _SEAT_RE.search(message)
    if m and "add" not in q:
        updated["seat_count"] = int(m.group(1))

    updated["turn_count"] = int(updated.get("turn_count", 0)) + 1
    return updated


class ShortTermMemoryService:
    """Persistent process-local ADK SessionService keyed by (user_id, thread_id)."""

    def __init__(self, settings: ResilienceSettings, metrics: MetricsRegistry) -> None:
        self.settings = settings
        self.metrics = metrics
        self.service_name = "recipe-05-short-memory"
        self.router: ResilientLlm = build_resilient_model(
            settings, service_name=self.service_name, metrics=metrics
        )
        self.agent = LlmAgent(
            name="cloudpulse_thread_memory_copilot",
            model=self.router,
            instruction=(
                "You are CloudPulse Support Copilot with short-term conversation memory. "
                "Use earlier turns in this thread to resolve pronouns like 'our workspace' or 'us'."
            ),
        )
        self.session_service = InMemorySessionService()
        self.runner = Runner(
            agent=self.agent,
            app_name=self.service_name,
            session_service=self.session_service,
        )
        self._thread_meta: dict[tuple[str, str], dict[str, Any]] = {}

    def provider_health(self) -> list[dict[str, Any]]:
        return self.router.provider_health()

    async def get_thread(self, *, user_id: str, thread_id: str) -> dict[str, Any] | None:
        session = await self.session_service.get_session(
            app_name=self.service_name, user_id=user_id, session_id=thread_id
        )
        if session is None:
            return None
        meta = self._thread_meta.get((user_id, thread_id), {})
        return {
            "thread_id": thread_id,
            "user_id": user_id,
            "event_count": len(session.events),
            "state": meta,
        }

    async def delete_thread(self, *, user_id: str, thread_id: str) -> bool:
        existing = await self.session_service.get_session(
            app_name=self.service_name, user_id=user_id, session_id=thread_id
        )
        if existing is None:
            return False
        await self.session_service.delete_session(
            app_name=self.service_name, user_id=user_id, session_id=thread_id
        )
        self._thread_meta.pop((user_id, thread_id), None)
        return True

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
                "phase": "loading_thread",
                "recipe": "05-short-term-memory-session-service",
                "thread_id": thread_id,
                "request_id": request_id,
            },
        )

        session = await self.session_service.get_session(
            app_name=self.service_name, user_id=user_id, session_id=thread_id
        )
        if session is None:
            session = await self.session_service.create_session(
                app_name=self.service_name, user_id=user_id, session_id=thread_id
            )

        prior_meta = self._thread_meta.get((user_id, thread_id), {"turn_count": 0})
        updated_meta = _extract_thread_hints(message, prior_meta)
        self._thread_meta[(user_id, thread_id)] = updated_meta

        budget = BudgetGuard(limit_usd=max_budget_usd or self.settings.max_request_budget_usd)
        failover_queue: asyncio.Queue[ProviderFailoverEvent] = asyncio.Queue()
        run_ctx = RequestRunContext(budget_guard=budget, on_failover=failover_queue.put_nowait)

        user_content = types.Content(role="user", parts=[types.Part(text=message)])
        yield sse_event(
            "status",
            {"phase": "generating", "turn": updated_meta["turn_count"], "request_id": request_id},
        )

        streamed_any_partial = False
        final_text = ""

        try:
            chaos_val = chaos_header if self.settings.enable_chaos_headers else None
            with ChaosContext(chaos_val), RunContextScope(run_ctx):
                async for event in self.runner.run_async(
                    user_id=user_id,
                    session_id=thread_id,
                    new_message=user_content,
                    run_config=RunConfig(streaming_mode=StreamingMode.SSE),
                ):
                    while not failover_queue.empty():
                        yield sse_event("provider_failover", failover_queue.get_nowait().to_dict())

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

            yield sse_event("budget", budget.snapshot().to_dict())
            yield sse_event(
                "done",
                {
                    "request_id": request_id,
                    "thread_id": thread_id,
                    "thread_state": updated_meta,
                    "provider_used": run_ctx.provider_used or "unknown",
                    "failover_occurred": len(run_ctx.failover_events) > 0,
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
            yield sse_event("error", {"code": "internal_error", "message": "Internal thread memory error.", "request_id": request_id})
