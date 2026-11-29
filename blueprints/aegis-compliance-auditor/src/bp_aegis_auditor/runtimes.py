"""Dual-Runtime Engine: executes all 4 forkable Aegis stages on BOTH Google ADK and LangGraph."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncGenerator
from contextvars import ContextVar
from typing import Any, TypedDict

from adk_resilience import (
    AllProvidersExhaustedError,
    BudgetExceededError,
    BudgetGuard,
    ChaosContext,
    CircuitBreaker,
    MetricsRegistry,
    NonRetriableProviderError,
    ProviderFailoverEvent,
    ProviderSpec,
    RequestRunContext,
    ResilienceSettings,
    ResilientLlm,
    RunContextScope,
    redact_secrets,
    sse_event,
)
from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.models.google_llm import Gemini
from google.adk.models.lite_llm import LiteLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from langgraph.graph import END, START, StateGraph
from r07_observability.tracing import build_tracer, redact_span_value

from bp_aegis_auditor.adapters import (
    ComplianceKnowledgeAdapter,
    JiraRemediationMcpLedger,
    LiveRegulatoryAdapter,
    evaluate_compliance_guardrails,
)
from bp_aegis_auditor.mock_auditor_llm import AegisMockLlm
from bp_aegis_auditor.stages import STAGES_BY_ID, StageSpec

_ACTIVE_USER: ContextVar[str] = ContextVar("aegis_active_user", default="auditor")
_REQ_SOURCES: ContextVar[list[dict[str, Any]] | None] = ContextVar("aegis_req_sources", default=None)
_REQ_VERDICTS: ContextVar[list[dict[str, Any]] | None] = ContextVar("aegis_req_verdicts", default=None)
_REQ_PROPOSALS: ContextVar[list[dict[str, Any]] | None] = ContextVar("aegis_req_proposals", default=None)
_REQ_FILTERED_UNVERIFIED: ContextVar[list[str] | None] = ContextVar("aegis_req_filtered", default=None)


class AuditGraphState(TypedDict, total=False):
    message: str
    user_id: str
    stage_id: str
    guardrail_allowed: bool
    guardrail_verdict: dict[str, Any]
    kb_result: dict[str, Any]
    live_result: dict[str, Any]
    proposal: dict[str, Any] | None
    final_answer: str
    nodes_executed: list[str]


def _build_aegis_router(
    settings: ResilienceSettings,
    *,
    service_name: str,
    metrics: MetricsRegistry,
    allow_failover: bool,
) -> ResilientLlm:
    providers: list[ProviderSpec] = []
    if settings.provider_mode.lower() == "live":
        if settings.gemini_api_key:
            providers.append(
                ProviderSpec(
                    name="gemini",
                    model_id=settings.gemini_model,
                    llm=Gemini(model=settings.gemini_model),
                    tier="primary",
                    supports_native_google_search=True,
                )
            )
        if allow_failover and settings.anthropic_api_key:
            providers.append(
                ProviderSpec(
                    name="claude",
                    model_id=settings.anthropic_model,
                    llm=LiteLlm(model=settings.anthropic_model),
                    tier="fallback-1",
                )
            )
        if allow_failover and settings.openai_api_key:
            providers.append(
                ProviderSpec(
                    name="openai",
                    model_id=settings.openai_model,
                    llm=LiteLlm(model=settings.openai_model),
                    tier="fallback-2",
                )
            )
        if allow_failover and settings.ollama_base_url:
            providers.append(
                ProviderSpec(
                    name="ollama",
                    model_id=settings.ollama_model,
                    llm=LiteLlm(model=settings.ollama_model, api_base=settings.ollama_base_url),
                    tier="fallback-local",
                )
            )

    if not providers:
        providers = [
            ProviderSpec(
                name="gemini",
                model_id="mock/gemini-primary",
                llm=AegisMockLlm(model="aegis-mock/gemini", provider_label="gemini-2.5-pro (mock)"),
                tier="primary",
                supports_native_google_search=True,
            )
        ]
        if allow_failover:
            providers.extend(
                [
                    ProviderSpec(
                        name="claude",
                        model_id="mock/claude-fallback",
                        llm=AegisMockLlm(
                            model="aegis-mock/claude",
                            provider_label="anthropic/claude-sonnet-4-5 (mock fallback)",
                        ),
                        tier="fallback-1",
                    ),
                    ProviderSpec(
                        name="ollama",
                        model_id="mock/ollama-local",
                        llm=AegisMockLlm(
                            model="aegis-mock/ollama",
                            provider_label="ollama/llama3.2 (mock local fallback)",
                        ),
                        tier="fallback-local",
                    ),
                ]
            )

    return ResilientLlm(
        model=f"resilient/{service_name}",
        providers=providers,
        circuit_breaker=CircuitBreaker(
            failure_threshold=settings.circuit_failure_threshold,
            cooldown_seconds=settings.circuit_cooldown_seconds,
        ),
        service_name=service_name,
        metrics=metrics,
        enable_chaos=settings.enable_chaos_headers,
    )


class AegisDualRuntimeService:
    """Runs any of the 4 forkable compliance stages on EITHER Google ADK or LangGraph."""

    def __init__(self, settings: ResilienceSettings, metrics: MetricsRegistry) -> None:
        self.settings = settings
        self.metrics = metrics
        self.service_name = "blueprint-aegis-auditor"
        self.kb_adapter = ComplianceKnowledgeAdapter()
        self.live_adapter = LiveRegulatoryAdapter()
        self.mcp_ledger = JiraRemediationMcpLedger()
        self.tracer_provider, self.trace_exporter = build_tracer(self.service_name)
        self.tracer = self.tracer_provider.get_tracer(self.service_name)
        self.guardrail_blocks: dict[str, int] = {}

        # Stages 01-02 intentionally use single-provider (no failover) to prove Stage 03-04 resilience gain
        self.single_router = _build_aegis_router(
            settings, service_name=f"{self.service_name}-single", metrics=metrics, allow_failover=False
        )
        self.resilient_router = _build_aegis_router(
            settings, service_name=self.service_name, metrics=metrics, allow_failover=True
        )
        self.session_service = InMemorySessionService()

        self._adk_runners: dict[str, Runner] = {}
        self._langgraph_apps: dict[str, Any] = {}
        for stage_id, spec in STAGES_BY_ID.items():
            self._adk_runners[stage_id] = self._build_adk_runner(spec)
            self._langgraph_apps[stage_id] = self._build_langgraph(spec)

    def provider_health(self) -> list[dict[str, Any]]:
        return self.resilient_router.provider_health()

    def _router_for(self, spec: StageSpec) -> ResilientLlm:
        return self.resilient_router if spec.use_failover_chain else self.single_router

    def _make_tools(self, spec: StageSpec) -> list[Any]:
        tools: list[Any] = []

        if spec.use_kb:
            def retrieve_sop_and_regulations(query: str) -> dict[str, Any]:
                """Retrieve compiled enterprise SOPs and matching regulatory clauses."""
                with self.tracer.start_as_current_span("adapter.pinecone_kb_retrieve") as span:
                    span.set_attribute("query.preview", redact_span_value(query))
                    res = self.kb_adapter.retrieve(query)
                    span.set_attribute("kb.citations", len(res.get("citations", [])))
                    sink = _REQ_SOURCES.get()
                    if sink is not None:
                        sink.extend(res.get("citations", []))
                    return res

            tools.append(retrieve_sop_and_regulations)

        if spec.use_live_grounding:
            def search_live_regulatory_advisories(query: str) -> dict[str, Any]:
                """Query live regulatory bulletins with source reliability filtering (drops tier-3 rumors)."""
                with self.tracer.start_as_current_span("adapter.tavily_live_grounding") as span:
                    res = self.live_adapter.search_live(query)
                    span.set_attribute("live.verified_count", res["verified_count"])
                    span.set_attribute("live.filtered_unverified", res["filtered_unverified_count"])
                    sink = _REQ_SOURCES.get()
                    if sink is not None:
                        sink.extend(res.get("citations", []))
                    filt = _REQ_FILTERED_UNVERIFIED.get()
                    if filt is not None:
                        filt.extend(res.get("filtered_ids", []))
                    return res

            tools.append(search_live_regulatory_advisories)

        if spec.use_mcp_actions:
            def propose_jira_remediation(
                sop_id: str,
                clause_id: str,
                severity: str,
                title: str,
                remediation_plan: str,
            ) -> dict[str, Any]:
                """Propose a Jira remediation ticket awaiting human approval before MCP filing."""
                with self.tracer.start_as_current_span("adapter.jira_mcp_propose"):
                    rec = self.mcp_ledger.propose(
                        sop_id=sop_id,
                        clause_id=clause_id,
                        severity=severity,
                        title=title,
                        remediation_plan=remediation_plan,
                        requested_by=_ACTIVE_USER.get(),
                    )
                    serialized = rec.to_dict()
                    sink = _REQ_PROPOSALS.get()
                    if sink is not None:
                        sink.append(serialized)
                    return serialized

            tools.append(propose_jira_remediation)

        return tools

    def _build_adk_runner(self, spec: StageSpec) -> Runner:
        router = self._router_for(spec)
        tools = self._make_tools(spec)

        before_cb = None
        after_cb = None
        if spec.use_guardrails:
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
                verdict = evaluate_compliance_guardrails(user_text)
                sink = _REQ_VERDICTS.get()
                if sink is not None:
                    sink.append(verdict.to_dict())
                if not verdict.allowed:
                    self.guardrail_blocks[verdict.rule] = self.guardrail_blocks.get(verdict.rule, 0) + 1
                    self.metrics.guardrail_blocks.labels(
                        service=self.service_name, stage="before_model", rule=verdict.rule
                    ).inc()
                    return LlmResponse(
                        content=types.Content(
                            role="model",
                            parts=[types.Part(text=f"[Aegis Guardrail Blocked · {verdict.rule}] {verdict.reason}")],
                        ),
                        partial=False,
                    )
                return None

            def after_model_guardrail(
                callback_context: CallbackContext, llm_response: LlmResponse
            ) -> LlmResponse | None:
                if not llm_response.content or not llm_response.content.parts:
                    return None
                parts = [
                    types.Part(text=redact_secrets(p.text)) if getattr(p, "text", None) else p
                    for p in llm_response.content.parts
                ]
                return LlmResponse(
                    content=types.Content(role="model", parts=parts),
                    partial=llm_response.partial,
                    usage_metadata=llm_response.usage_metadata,
                )

            before_cb = before_model_guardrail
            after_cb = after_model_guardrail

        agent = LlmAgent(
            name=f"aegis_{spec.stage_id}",
            model=router,
            instruction=spec.instruction,
            tools=tools,
            before_model_callback=before_cb,
            after_model_callback=after_cb,
            generate_content_config=types.GenerateContentConfig(max_output_tokens=spec.token_cap),
        )
        return Runner(
            agent=agent,
            app_name=f"{self.service_name}_{spec.stage_id}",
            session_service=self.session_service,
        )

    def _build_langgraph(self, spec: StageSpec) -> Any:
        """Build an equivalent LangGraph StateGraph implementing the exact same stage contract."""
        router = self._router_for(spec)

        async def guardrail_node(state: AuditGraphState) -> AuditGraphState:
            nodes = [*state.get("nodes_executed", []), "guardrail_node"]
            if not spec.use_guardrails:
                return {"guardrail_allowed": True, "nodes_executed": nodes}
            verdict = evaluate_compliance_guardrails(state["message"])
            sink = _REQ_VERDICTS.get()
            if sink is not None:
                sink.append(verdict.to_dict())
            if not verdict.allowed:
                self.guardrail_blocks[verdict.rule] = self.guardrail_blocks.get(verdict.rule, 0) + 1
                self.metrics.guardrail_blocks.labels(
                    service=self.service_name, stage="langgraph_guardrail", rule=verdict.rule
                ).inc()
                return {
                    "guardrail_allowed": False,
                    "guardrail_verdict": verdict.to_dict(),
                    "final_answer": f"[Aegis Guardrail Blocked · {verdict.rule}] {verdict.reason}",
                    "nodes_executed": nodes,
                }
            return {"guardrail_allowed": True, "guardrail_verdict": verdict.to_dict(), "nodes_executed": nodes}

        async def retrieve_node(state: AuditGraphState) -> AuditGraphState:
            nodes = [*state.get("nodes_executed", []), "retrieve_node"]
            kb_res: dict[str, Any] = {}
            live_res: dict[str, Any] = {}
            if spec.use_kb:
                with self.tracer.start_as_current_span("langgraph.pinecone_kb_retrieve"):
                    kb_res = self.kb_adapter.retrieve(state["message"])
                    sink = _REQ_SOURCES.get()
                    if sink is not None:
                        sink.extend(kb_res.get("citations", []))
            if spec.use_live_grounding:
                with self.tracer.start_as_current_span("langgraph.tavily_live_grounding"):
                    live_res = self.live_adapter.search_live(state["message"])
                    sink = _REQ_SOURCES.get()
                    if sink is not None:
                        sink.extend(live_res.get("citations", []))
                    filt = _REQ_FILTERED_UNVERIFIED.get()
                    if filt is not None:
                        filt.extend(live_res.get("filtered_ids", []))
            return {"kb_result": kb_res, "live_result": live_res, "nodes_executed": nodes}

        async def mcp_propose_node(state: AuditGraphState) -> AuditGraphState:
            nodes = [*state.get("nodes_executed", []), "mcp_propose_node"]
            if not spec.use_mcp_actions:
                return {"proposal": None, "nodes_executed": nodes}
            q = state["message"].lower()
            if not any(k in q for k in ("jira", "ticket", "remediation", "file", "propose")):
                return {"proposal": None, "nodes_executed": nodes}
            sops = state.get("kb_result", {}).get("sops", [])
            clauses = state.get("kb_result", {}).get("clauses", [])
            sop_id = sops[0]["sop_id"] if sops else "SOP-AI-003"
            clause_id = clauses[0]["clause_id"] if clauses else "EU-AI-ACT-ART-14"
            with self.tracer.start_as_current_span("langgraph.jira_mcp_propose"):
                rec = self.mcp_ledger.propose(
                    sop_id=sop_id,
                    clause_id=clause_id,
                    severity="critical",
                    title=f"Remediate {sop_id} gap against {clause_id}",
                    remediation_plan=f"Update {sop_id} controls to satisfy {clause_id}.",
                    requested_by=state.get("user_id", "auditor"),
                )
                serialized = rec.to_dict()
                sink = _REQ_PROPOSALS.get()
                if sink is not None:
                    sink.append(serialized)
                return {"proposal": serialized, "nodes_executed": nodes}

        async def synthesize_node(state: AuditGraphState) -> AuditGraphState:
            nodes = [*state.get("nodes_executed", []), "synthesize_node"]
            contents: list[types.Content] = [
                types.Content(role="user", parts=[types.Part(text=state["message"])])
            ]
            # Pass retrieved evidence as structured tool-response parts into ResilientLlm
            tool_parts: list[types.Part] = []
            if spec.use_kb:
                tool_parts.append(
                    types.Part(
                        function_response=types.FunctionResponse(
                            name="retrieve_sop_and_regulations",
                            response=state.get("kb_result", {}),
                        )
                    )
                )
            if spec.use_live_grounding:
                tool_parts.append(
                    types.Part(
                        function_response=types.FunctionResponse(
                            name="search_live_regulatory_advisories",
                            response=state.get("live_result", {}),
                        )
                    )
                )
            if state.get("proposal"):
                tool_parts.append(
                    types.Part(
                        function_response=types.FunctionResponse(
                            name="propose_jira_remediation",
                            response=state["proposal"],
                        )
                    )
                )
            if tool_parts:
                contents.append(types.Content(role="user", parts=tool_parts))

            llm_req = LlmRequest(
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=spec.instruction,
                    max_output_tokens=spec.token_cap,
                ),
            )
            final_text = ""
            async for resp in router.generate_content_async(llm_req, stream=False):
                if resp.content and resp.content.parts:
                    final_text = "".join(p.text for p in resp.content.parts if getattr(p, "text", None))
            if spec.use_guardrails:
                final_text = redact_secrets(final_text)
            return {"final_answer": final_text, "nodes_executed": nodes}

        def route_after_guardrail(state: AuditGraphState) -> str:
            return "end_blocked" if not state.get("guardrail_allowed", True) else "continue"

        graph = StateGraph(AuditGraphState)
        graph.add_node("guardrail_node", guardrail_node)
        graph.add_node("retrieve_node", retrieve_node)
        graph.add_node("mcp_propose_node", mcp_propose_node)
        graph.add_node("synthesize_node", synthesize_node)

        graph.add_edge(START, "guardrail_node")
        graph.add_conditional_edges(
            "guardrail_node",
            route_after_guardrail,
            {"end_blocked": END, "continue": "retrieve_node"},
        )
        graph.add_edge("retrieve_node", "mcp_propose_node")
        graph.add_edge("mcp_propose_node", "synthesize_node")
        graph.add_edge("synthesize_node", END)
        return graph.compile()

    async def stream_run(
        self,
        *,
        message: str,
        stage: str,
        runtime: str,
        user_id: str,
        thread_id: str,
        request_id: str,
        chaos_header: str | None = None,
        max_budget_usd: float | None = None,
    ) -> AsyncGenerator[str, None]:
        spec = STAGES_BY_ID.get(stage, STAGES_BY_ID["04_production"])
        runtime_norm = "langgraph" if runtime == "langgraph" else "google-adk"

        with self.tracer.start_as_current_span(f"aegis.{runtime_norm}.{spec.stage_id}") as root_span:
            trace_id = f"{root_span.get_span_context().trace_id:032x}"
            root_span.set_attribute("aegis.stage", spec.stage_id)
            root_span.set_attribute("aegis.runtime", runtime_norm)
            root_span.set_attribute("input.preview", redact_span_value(message))

            yield sse_event(
                "status",
                {
                    "phase": f"running:{runtime_norm}:{spec.stage_id}",
                    "stage": spec.stage_id,
                    "runtime": runtime_norm,
                    "trace_id": trace_id if spec.use_tracing else None,
                    "request_id": request_id,
                },
            )

            budget = BudgetGuard(limit_usd=max_budget_usd or self.settings.max_request_budget_usd)
            failover_queue: asyncio.Queue[ProviderFailoverEvent] = asyncio.Queue()
            run_ctx = RequestRunContext(budget_guard=budget, on_failover=failover_queue.put_nowait)

            sources: list[dict[str, Any]] = []
            verdicts: list[dict[str, Any]] = []
            proposals: list[dict[str, Any]] = []
            filtered_ids: list[str] = []

            t_u = _ACTIVE_USER.set(user_id)
            t_s = _REQ_SOURCES.set(sources)
            t_v = _REQ_VERDICTS.set(verdicts)
            t_p = _REQ_PROPOSALS.set(proposals)
            t_f = _REQ_FILTERED_UNVERIFIED.set(filtered_ids)

            final_text = ""
            graph_nodes: list[str] = []

            try:
                chaos_val = chaos_header if self.settings.enable_chaos_headers else None
                with ChaosContext(chaos_val), RunContextScope(run_ctx):
                    if runtime_norm == "langgraph":
                        lg_app = self._langgraph_apps[spec.stage_id]
                        result: AuditGraphState = await lg_app.ainvoke(
                            {
                                "message": message,
                                "user_id": user_id,
                                "stage_id": spec.stage_id,
                                "nodes_executed": [],
                            }
                        )
                        while not failover_queue.empty():
                            yield sse_event("provider_failover", failover_queue.get_nowait().to_dict())
                        final_text = result.get("final_answer", "")
                        graph_nodes = result.get("nodes_executed", [])
                        if final_text:
                            yield sse_event("token", {"text": final_text})
                    else:
                        session_id = f"{thread_id}-{uuid.uuid4().hex[:6]}"
                        app_name = f"{self.service_name}_{spec.stage_id}"
                        await self.session_service.create_session(
                            app_name=app_name, user_id=user_id, session_id=session_id
                        )
                        runner = self._adk_runners[spec.stage_id]
                        user_content = types.Content(role="user", parts=[types.Part(text=message)])
                        streamed_partial = False
                        async for event in runner.run_async(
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
                                streamed_partial = True
                                yield sse_event("token", {"text": chunk})
                            else:
                                final_text = chunk
                                if not streamed_partial:
                                    yield sse_event("token", {"text": chunk})

                if spec.use_guardrails:
                    v = verdicts[-1] if verdicts else {"allowed": True, "stage": "before_model", "rule": "passed", "reason": "ok"}
                    yield sse_event("guardrail", v)

                if sources or spec.use_kb:
                    yield sse_event(
                        "sources",
                        {
                            "grounding_mode": "grounded_with_reliability_filter" if sources else "not_determinable",
                            "filtered_unverified_ids": filtered_ids,
                            "citations": sources,
                        },
                    )

                for prop in proposals:
                    yield sse_event("approval_required", prop)

                snap = budget.snapshot()
                yield sse_event("budget", snap.to_dict())
                yield sse_event(
                    "done",
                    {
                        "request_id": request_id,
                        "stage": spec.stage_id,
                        "runtime": runtime_norm,
                        "nodes_executed": graph_nodes,
                        "trace_id": trace_id if spec.use_tracing else None,
                        "provider_used": run_ctx.provider_used or ("short_circuited_by_guardrail" if (spec.use_guardrails and verdicts and not verdicts[-1]["allowed"]) else "unknown"),
                        "failover_occurred": len(run_ctx.failover_events) > 0,
                        "citation_count": len(sources),
                        "filtered_unverified_count": len(filtered_ids),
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
                yield sse_event("error", {"code": "providers_unavailable", "message": "Provider unavailable (failover is enabled starting in Stage 03 Optimized).", "request_id": request_id})
            except Exception:
                yield sse_event("error", {"code": "internal_error", "message": "Internal compliance auditor error.", "request_id": request_id})
            finally:
                _ACTIVE_USER.reset(t_u)
                _REQ_SOURCES.reset(t_s)
                _REQ_VERDICTS.reset(t_v)
                _REQ_PROPOSALS.reset(t_p)
                _REQ_FILTERED_UNVERIFIED.reset(t_f)
