"""Google ADK Action-Proposing Agent wired to HITL Approval & MCP Billing Ledger."""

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

from r09_actions_mcp.mcp_billing import ApprovalAndMcpLedger

_ACTIVE_USER: ContextVar[str] = ContextVar("r09_active_user", default="demo-user")
_PENDING_PROPOSALS: ContextVar[list[dict[str, Any]] | None] = ContextVar(
    "r09_pending_proposals", default=None
)


class ActionsMcpAgentService:
    """Allows the ADK agent to propose billing actions; FastAPI enforces approval + MCP execution."""

    def __init__(self, settings: ResilienceSettings, metrics: MetricsRegistry) -> None:
        self.settings = settings
        self.metrics = metrics
        self.service_name = "recipe-09-actions-mcp"
        self.ledger = ApprovalAndMcpLedger()
        self.router: ResilientLlm = build_resilient_model(
            settings, service_name=self.service_name, metrics=metrics
        )

        def propose_billing_action(
            invoice_id: str, action_type: str, amount_usd: float, reason: str
        ) -> dict[str, Any]:
            """Create a policy-checked billing credit or refund proposal awaiting human approval."""
            rec = self.ledger.propose(
                invoice_id=invoice_id,
                action_type=action_type,
                amount_usd=amount_usd,
                reason=reason,
                requested_by_user=_ACTIVE_USER.get(),
            )
            serialized = rec.to_dict()
            sink = _PENDING_PROPOSALS.get()
            if sink is not None:
                sink.append(serialized)
            return serialized

        self.agent = LlmAgent(
            name="cloudpulse_actions_mcp_copilot",
            model=self.router,
            instruction=(
                "You are CloudPulse Billing Copilot. When a user requests an SLA credit or refund, "
                "call `propose_billing_action` to submit a pending approval proposal. Never claim "
                "that money has already been refunded before human approval."
            ),
            tools=[propose_billing_action],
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
            {"phase": "evaluating_action", "recipe": "09-actions-mcp-human-approval", "request_id": request_id},
        )

        session_id = f"{thread_id}-{uuid.uuid4().hex[:6]}"
        await self.session_service.create_session(
            app_name=self.service_name, user_id=user_id, session_id=session_id
        )

        budget = BudgetGuard(limit_usd=max_budget_usd or self.settings.max_request_budget_usd)
        failover_queue: asyncio.Queue[ProviderFailoverEvent] = asyncio.Queue()
        run_ctx = RequestRunContext(budget_guard=budget, on_failover=failover_queue.put_nowait)
        proposals: list[dict[str, Any]] = []
        u_token = _ACTIVE_USER.set(user_id)
        p_token = _PENDING_PROPOSALS.set(proposals)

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

            for prop in proposals:
                yield sse_event("approval_required", prop)

            yield sse_event("budget", budget.snapshot().to_dict())
            yield sse_event(
                "done",
                {
                    "request_id": request_id,
                    "provider_used": run_ctx.provider_used or "unknown",
                    "failover_occurred": len(run_ctx.failover_events) > 0,
                    "pending_approvals": len(proposals),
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
            yield sse_event("error", {"code": "internal_error", "message": "Internal action workflow error.", "request_id": request_id})
        finally:
            _ACTIVE_USER.reset(u_token)
            _PENDING_PROPOSALS.reset(p_token)
