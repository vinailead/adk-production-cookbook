"""Unified CloudPulse Ops Command Center ADK service composing all 10 cookbook pillars."""

from __future__ import annotations

import asyncio
import os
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
    redact_secrets,
    sse_event,
)
from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from r02_knowledge.knowledge import CloudPulseKnowledgeStore
from r03_grounding.grounding import LiveGroundingStore
from r06_long_memory.memory_store import DurableUserMemoryStore
from r07_observability.tracing import build_tracer, redact_span_value
from r08_guardrails.policy import evaluate_input_guardrails
from r09_actions_mcp.mcp_billing import ApprovalAndMcpLedger

_ACTIVE_USER: ContextVar[str] = ContextVar("bp_active_user", default="demo-user")
_REQ_SOURCES: ContextVar[list[dict[str, Any]] | None] = ContextVar("bp_req_sources", default=None)
_REQ_VERDICTS: ContextVar[list[dict[str, Any]] | None] = ContextVar("bp_req_verdicts", default=None)
_REQ_PROPOSALS: ContextVar[list[dict[str, Any]] | None] = ContextVar("bp_req_proposals", default=None)


class CloudPulseOpsService:
    """End-to-end reference application unifying RAG, grounding, memory, OTel, guardrails, and MCP approvals."""

    def __init__(
        self,
        settings: ResilienceSettings,
        metrics: MetricsRegistry,
        *,
        db_path: str | None = None,
    ) -> None:
        self.settings = settings
        self.metrics = metrics
        self.service_name = "blueprint-cloudpulse-ops"
        self.kb_store = CloudPulseKnowledgeStore()
        self.live_store = LiveGroundingStore()
        self.memory_store = DurableUserMemoryStore(
            db_path or os.getenv("MEMORY_DB_PATH", ":memory:")
        )
        self.ledger = ApprovalAndMcpLedger()
        self.tracer_provider, self.trace_exporter = build_tracer(self.service_name)
        self.tracer = self.tracer_provider.get_tracer(self.service_name)
        self.guardrail_blocks: dict[str, int] = {"prompt_injection": 0, "off_topic_or_unsafe": 0}
        self.router: ResilientLlm = build_resilient_model(
            settings, service_name=self.service_name, metrics=metrics
        )

        def before_model_guardrail(
            callback_context: CallbackContext, llm_request: LlmRequest
        ) -> LlmResponse | None:
            user_text = ""
            for content in reversed(llm_request.contents or []):
                if content.role == "user" and content.parts:
                    texts = [
                        p.text
                        for p in content.parts
                        if getattr(p, "text", None) and not getattr(p, "function_response", None)
                    ]
                    if texts:
                        user_text = "\n".join(texts)
                        break

            verdict = evaluate_input_guardrails(user_text)
            sink = _REQ_VERDICTS.get()
            if sink is not None:
                sink.append(verdict.to_dict())

            if not verdict.allowed:
                self.guardrail_blocks[verdict.rule] = self.guardrail_blocks.get(verdict.rule, 0) + 1
                self.metrics.guardrail_blocks.labels(
                    service=self.service_name, stage=verdict.stage, rule=verdict.rule
                ).inc()
                return LlmResponse(
                    content=types.Content(
                        role="model",
                        parts=[
                            types.Part(
                                text=(
                                    f"[CloudPulse Ops Guardrail · {verdict.rule}] {verdict.reason}"
                                )
                            )
                        ],
                    ),
                    partial=False,
                )
            return None

        def after_model_guardrail(
            callback_context: CallbackContext, llm_response: LlmResponse
        ) -> LlmResponse | None:
            if not llm_response.content or not llm_response.content.parts:
                return None
            changed = False
            parts: list[types.Part] = []
            for p in llm_response.content.parts:
                if getattr(p, "text", None):
                    clean = redact_secrets(p.text)
                    if clean != p.text:
                        changed = True
                    parts.append(types.Part(text=clean))
                else:
                    parts.append(p)
            if changed:
                return LlmResponse(
                    content=types.Content(role="model", parts=parts),
                    partial=llm_response.partial,
                    usage_metadata=llm_response.usage_metadata,
                )
            return None

        def search_cloudpulse_kb(query: str, top_k: int = 3) -> dict[str, Any]:
            """Search compiled CloudPulse SLA, billing, refund, rate-limit, and security policies."""
            with self.tracer.start_as_current_span("tool.search_cloudpulse_kb") as span:
                span.set_attribute("kb.query_preview", redact_span_value(query))
                hits = self.kb_store.search(query, top_k=top_k)
                serialized = [h.to_dict() for h in hits]
                span.set_attribute("kb.hit_count", len(serialized))
                sink = _REQ_SOURCES.get()
                if sink is not None:
                    sink.extend(serialized)
                return {"status": "found" if serialized else "not_determinable", "citations": serialized}

        def check_live_cloudpulse_status(query: str) -> dict[str, Any]:
            """Query live regional status incidents and recent product/billing updates."""
            with self.tracer.start_as_current_span("tool.check_live_cloudpulse_status") as span:
                span.set_attribute("status.query_preview", redact_span_value(query))
                result = self.live_store.query(query)
                sink = _REQ_SOURCES.get()
                if sink is not None:
                    sink.extend(result.get("sources", []))
                return result

        def save_user_preference(key: str, value: str) -> dict[str, Any]:
            """Persist a durable customer billing preference scoped to the active user_id."""
            with self.tracer.start_as_current_span("tool.save_user_preference"):
                return self.memory_store.upsert(user_id=_ACTIVE_USER.get(), key=key, value=value)

        def recall_user_memories(query: str) -> dict[str, Any]:
            """Recall durable customer preferences scoped strictly to the active user_id."""
            with self.tracer.start_as_current_span("tool.recall_user_memories"):
                items = self.memory_store.search_for_user(_ACTIVE_USER.get(), query)
                return {"user_id": _ACTIVE_USER.get(), "count": len(items), "memories": items}

        def propose_billing_action(
            invoice_id: str, action_type: str, amount_usd: float, reason: str
        ) -> dict[str, Any]:
            """Propose an SLA credit or refund awaiting human approval before MCP execution."""
            with self.tracer.start_as_current_span("tool.propose_billing_action"):
                rec = self.ledger.propose(
                    invoice_id=invoice_id,
                    action_type=action_type,
                    amount_usd=amount_usd,
                    reason=reason,
                    requested_by_user=_ACTIVE_USER.get(),
                )
                serialized = rec.to_dict()
                sink = _REQ_PROPOSALS.get()
                if sink is not None:
                    sink.append(serialized)
                return serialized

        self.agent = LlmAgent(
            name="cloudpulse_ops_command_agent",
            model=self.router,
            instruction=(
                "You are CloudPulse Ops Command Center Copilot. Ground policy answers in "
                "search_cloudpulse_kb, check live incidents with check_live_cloudpulse_status, "
                "manage account preferences via save_user_preference/recall_user_memories, and "
                "submit billing credits/refunds strictly via propose_billing_action."
            ),
            tools=[
                search_cloudpulse_kb,
                check_live_cloudpulse_status,
                save_user_preference,
                recall_user_memories,
                propose_billing_action,
            ],
            before_model_callback=before_model_guardrail,
            after_model_callback=after_model_guardrail,
        )
        self.session_service = InMemorySessionService()
        self.runner = Runner(
            agent=self.agent,
            app_name=self.service_name,
            session_service=self.session_service,
        )

    def provider_health(self) -> list[dict[str, Any]]:
        return self.router.provider_health()

    def ops_summary(self) -> dict[str, Any]:
        providers = self.provider_health()
        approvals = self.ledger.list_approvals()
        return {
            "service": self.service_name,
            "provider_mode": self.settings.provider_mode,
            "healthy_providers": sum(1 for p in providers if p["state"] == "closed"),
            "total_providers": len(providers),
            "indexed_kb_docs": len(self.kb_store.documents),
            "live_feed_version": self.live_store.feed_version,
            "pending_approvals": sum(1 for a in approvals if a["status"] == "pending_approval"),
            "executed_mcp_actions": sum(1 for a in approvals if a["status"] == "approved_executed"),
            "audit_events": len(self.ledger.list_audit_log()),
            "traces_captured": len(self.trace_exporter.list_traces()),
            "guardrail_blocks": dict(self.guardrail_blocks),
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
        with self.tracer.start_as_current_span("agent.run") as root_span:
            trace_id = f"{root_span.get_span_context().trace_id:032x}"
            root_span.set_attribute("request.id", request_id)
            root_span.set_attribute("user.id", user_id)
            root_span.set_attribute("thread.id", thread_id)
            root_span.set_attribute("input.preview", redact_span_value(message))

            yield sse_event(
                "status",
                {
                    "phase": "ops_pipeline_started",
                    "blueprint": "cloudpulse-ops-command-center",
                    "trace_id": trace_id,
                    "request_id": request_id,
                },
            )

            session = await self.session_service.get_session(
                app_name=self.service_name, user_id=user_id, session_id=thread_id
            )
            if session is None:
                await self.session_service.create_session(
                    app_name=self.service_name, user_id=user_id, session_id=thread_id
                )

            budget = BudgetGuard(limit_usd=max_budget_usd or self.settings.max_request_budget_usd)
            failover_queue: asyncio.Queue[ProviderFailoverEvent] = asyncio.Queue()
            run_ctx = RequestRunContext(budget_guard=budget, on_failover=failover_queue.put_nowait)

            sources: list[dict[str, Any]] = []
            verdicts: list[dict[str, Any]] = []
            proposals: list[dict[str, Any]] = []

            t_user = _ACTIVE_USER.set(user_id)
            t_src = _REQ_SOURCES.set(sources)
            t_ver = _REQ_VERDICTS.set(verdicts)
            t_prop = _REQ_PROPOSALS.set(proposals)

            user_content = types.Content(role="user", parts=[types.Part(text=message)])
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
                            fe = failover_queue.get_nowait()
                            with self.tracer.start_as_current_span("llm.provider_failover") as fs:
                                fs.set_attribute("failover.from", fe.from_provider)
                                fs.set_attribute("failover.to", fe.to_provider)
                                fs.set_attribute("failover.reason", fe.reason)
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

                last_verdict = verdicts[-1] if verdicts else {"allowed": True, "stage": "before_model", "rule": "passed", "reason": "ok"}
                yield sse_event("guardrail", last_verdict)
                if sources:
                    origins = {s.get("origin") for s in sources}
                    mode = (
                        "hybrid"
                        if ("static_kb" in origins and bool(origins & {"live_status", "live_updates"}))
                        else "live_only"
                        if bool(origins & {"live_status", "live_updates"})
                        else "static_kb_only"
                    )
                    yield sse_event("sources", {"grounding_mode": mode, "citations": sources})
                for prop in proposals:
                    yield sse_event("approval_required", prop)

                mems = self.memory_store.list_for_user(user_id)
                if mems:
                    yield sse_event("memory", {"user_id": user_id, "count": len(mems), "items": mems})

                snap = budget.snapshot()
                root_span.set_attribute("llm.provider_used", run_ctx.provider_used or "short_circuited_by_guardrail")
                root_span.set_attribute("llm.spent_usd", snap.spent_usd)

                yield sse_event("budget", snap.to_dict())
                yield sse_event(
                    "done",
                    {
                        "request_id": request_id,
                        "trace_id": trace_id,
                        "provider_used": run_ctx.provider_used or "short_circuited_by_guardrail",
                        "failover_occurred": len(run_ctx.failover_events) > 0,
                        "guardrail_allowed": last_verdict["allowed"],
                        "pending_approvals": len(proposals),
                        "citation_count": len(sources),
                        "final_chars": len(final_text),
                    },
                )
            except BudgetExceededError:
                yield sse_event("budget", budget.snapshot().to_dict())
                yield sse_event("error", {"code": "budget_exceeded", "message": "Spend cap reached.", "trace_id": trace_id, "request_id": request_id})
            except NonRetriableProviderError:
                yield sse_event("error", {"code": "invalid_provider_request", "message": "Upstream rejected schema.", "trace_id": trace_id, "request_id": request_id})
            except AllProvidersExhaustedError:
                yield sse_event("error", {"code": "providers_unavailable", "message": "All providers unavailable.", "trace_id": trace_id, "request_id": request_id})
            except Exception:
                yield sse_event("error", {"code": "internal_error", "message": "Internal command center error.", "trace_id": trace_id, "request_id": request_id})
            finally:
                _ACTIVE_USER.reset(t_user)
                _REQ_SOURCES.reset(t_src)
                _REQ_VERDICTS.reset(t_ver)
                _REQ_PROPOSALS.reset(t_prop)
