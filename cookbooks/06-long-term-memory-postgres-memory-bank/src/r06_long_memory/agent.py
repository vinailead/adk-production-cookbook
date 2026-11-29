"""Google ADK Long-Term User Memory Agent with strict tenant scoping."""

from __future__ import annotations

import asyncio
import os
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

from r06_long_memory.memory_store import DurableUserMemoryStore

_ACTIVE_USER_ID: ContextVar[str] = ContextVar("r06_active_user_id", default="demo-user")


class LongTermMemoryService:
    """Combines short-term ADK sessions with durable cross-thread user memory."""

    def __init__(
        self,
        settings: ResilienceSettings,
        metrics: MetricsRegistry,
        *,
        db_path: str | None = None,
    ) -> None:
        self.settings = settings
        self.metrics = metrics
        self.service_name = "recipe-06-long-memory"
        resolved_db = db_path or os.getenv("MEMORY_DB_PATH", ":memory:")
        self.memory_store = DurableUserMemoryStore(resolved_db)
        self.router: ResilientLlm = build_resilient_model(
            settings, service_name=self.service_name, metrics=metrics
        )

        def save_user_preference(key: str, value: str) -> dict[str, Any]:
            """Persist a verified user billing or account preference for future threads."""
            uid = _ACTIVE_USER_ID.get()
            return self.memory_store.upsert(user_id=uid, key=key, value=value)

        def recall_user_memories(query: str) -> dict[str, Any]:
            """Recall durable billing/account preferences strictly for the active user_id."""
            uid = _ACTIVE_USER_ID.get()
            memories = self.memory_store.search_for_user(uid, query)
            return {"user_id": uid, "count": len(memories), "memories": memories}

        self.agent = LlmAgent(
            name="cloudpulse_long_memory_copilot",
            model=self.router,
            instruction=(
                "You are CloudPulse Support Copilot with durable cross-thread customer memory. "
                "When the customer asks you to remember a preference, call `save_user_preference`. "
                "When answering account questions in a new thread, call `recall_user_memories` first."
            ),
            tools=[save_user_preference, recall_user_memories],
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
        yield sse_event(
            "status",
            {
                "phase": "loading_user_memory",
                "recipe": "06-long-term-memory-postgres-memory-bank",
                "user_id": user_id,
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
        user_token = _ACTIVE_USER_ID.set(user_id)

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

            memories = self.memory_store.list_for_user(user_id)
            yield sse_event("memory", {"user_id": user_id, "count": len(memories), "items": memories})
            yield sse_event("budget", budget.snapshot().to_dict())
            yield sse_event(
                "done",
                {
                    "request_id": request_id,
                    "user_id": user_id,
                    "stored_memory_count": len(memories),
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
            yield sse_event("error", {"code": "internal_error", "message": "Internal memory error.", "request_id": request_id})
        finally:
            _ACTIVE_USER_ID.reset(user_token)
