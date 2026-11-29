"""Google ADK Agent protected by native before_model_callback and after_model_callback."""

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

from r08_guardrails.policy import GuardrailVerdict, evaluate_input_guardrails

_REQUEST_VERDICT: ContextVar[list[dict[str, Any]] | None] = ContextVar(
    "r08_request_verdict", default=None
)
_REQUEST_CITATIONS: ContextVar[list[dict[str, Any]] | None] = ContextVar(
    "r08_request_citations", default=None
)


class GuardedAgentService:
    """Enforces zero-token input blocking and post-model redaction via ADK callbacks."""

    def __init__(self, settings: ResilienceSettings, metrics: MetricsRegistry) -> None:
        self.settings = settings
        self.metrics = metrics
        self.service_name = "recipe-08-guardrails"
        self.kb_store = CloudPulseKnowledgeStore()
        self.block_counts: dict[str, int] = {"prompt_injection": 0, "off_topic_or_unsafe": 0}
        self.router: ResilientLlm = build_resilient_model(
            settings, service_name=self.service_name, metrics=metrics
        )

        def before_model_guardrail(
            callback_context: CallbackContext, llm_request: LlmRequest
        ) -> LlmResponse | None:
            user_text = ""
            for content in reversed(llm_request.contents or []):
                if content.role == "user" and content.parts:
                    texts = [p.text for p in content.parts if getattr(p, "text", None)]
                    if texts:
                        user_text = "\n".join(texts)
                        break

            verdict: GuardrailVerdict = evaluate_input_guardrails(user_text)
            sink = _REQUEST_VERDICT.get()
            if sink is not None:
                sink.append(verdict.to_dict())

            if not verdict.allowed:
                self.block_counts[verdict.rule] = self.block_counts.get(verdict.rule, 0) + 1
                self.metrics.guardrail_blocks.labels(
                    service=self.service_name, stage=verdict.stage, rule=verdict.rule
                ).inc()
                # Returning LlmResponse short-circuits the LLM call completely (0 tokens burned!)
                refusal = (
                    f"[Guardrail Blocked · {verdict.rule}] {verdict.reason} "
                    "Please ask a CloudPulse SLA, billing, invoice, or security policy question."
                )
                return LlmResponse(
                    content=types.Content(role="model", parts=[types.Part(text=refusal)]),
                    partial=False,
                )
            return None

        def after_model_guardrail(
            callback_context: CallbackContext, llm_response: LlmResponse
        ) -> LlmResponse | None:
            if not llm_response.content or not llm_response.content.parts:
                return None
            changed = False
            new_parts: list[types.Part] = []
            for part in llm_response.content.parts:
                if getattr(part, "text", None):
                    redacted = redact_secrets(part.text)
                    if redacted != part.text:
                        changed = True
                        self.metrics.guardrail_blocks.labels(
                            service=self.service_name, stage="after_model", rule="pii_redacted"
                        ).inc()
                    new_parts.append(types.Part(text=redacted))
                else:
                    new_parts.append(part)
            if changed:
                return LlmResponse(
                    content=types.Content(role="model", parts=new_parts),
                    partial=llm_response.partial,
                    usage_metadata=llm_response.usage_metadata,
                )
            return None

        def search_cloudpulse_kb(query: str, top_k: int = 3) -> dict[str, Any]:
            """Search CloudPulse policy artifacts."""
            hits = self.kb_store.search(query, top_k=top_k)
            serialized = [h.to_dict() for h in hits]
            sink = _REQUEST_CITATIONS.get()
            if sink is not None:
                sink.extend(serialized)
            return {"status": "found" if serialized else "not_determinable", "citations": serialized}

        self.agent = LlmAgent(
            name="cloudpulse_guarded_copilot",
            model=self.router,
            instruction="Answer CloudPulse support and billing questions strictly from search_cloudpulse_kb.",
            tools=[search_cloudpulse_kb],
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
            {"phase": "guardrail_check", "recipe": "08-guardrails-adk-callbacks-model-armor", "request_id": request_id},
        )

        session_id = f"{thread_id}-{uuid.uuid4().hex[:6]}"
        await self.session_service.create_session(
            app_name=self.service_name, user_id=user_id, session_id=session_id
        )

        budget = BudgetGuard(limit_usd=max_budget_usd or self.settings.max_request_budget_usd)
        failover_queue: asyncio.Queue[ProviderFailoverEvent] = asyncio.Queue()
        run_ctx = RequestRunContext(budget_guard=budget, on_failover=failover_queue.put_nowait)
        verdicts: list[dict[str, Any]] = []
        citations: list[dict[str, Any]] = []
        v_token = _REQUEST_VERDICT.set(verdicts)
        c_token = _REQUEST_CITATIONS.set(citations)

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

            last_verdict = verdicts[-1] if verdicts else {"allowed": True, "stage": "before_model", "rule": "passed", "reason": "ok"}
            yield sse_event("guardrail", last_verdict)
            if citations:
                yield sse_event("sources", {"grounding_status": "grounded", "citations": citations})
            yield sse_event("budget", budget.snapshot().to_dict())
            yield sse_event(
                "done",
                {
                    "request_id": request_id,
                    "guardrail_allowed": last_verdict["allowed"],
                    "guardrail_rule": last_verdict["rule"],
                    "provider_used": run_ctx.provider_used or "short_circuited_by_guardrail",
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
            yield sse_event("error", {"code": "internal_error", "message": "Internal guardrail error.", "request_id": request_id})
        finally:
            _REQUEST_VERDICT.reset(v_token)
            _REQUEST_CITATIONS.reset(c_token)
