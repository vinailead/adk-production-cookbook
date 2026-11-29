"""Stage 03 — Optimized: Adds Deep Multi-Step Orchestration + OpenTelemetry/LangSmith Tracing."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class _StageDef:
    stage_id: str = "03_optimized"
    order: int = 3
    label: str = "03 · Optimized"
    tagline: str = "Adds multi-step specialist orchestration (ADK / LangGraph Deep Agent), token caps, and OTel/LangSmith span trees."
    fork_file: str = "blueprints/aegis-compliance-auditor/src/bp_aegis_auditor/stages/stage_03_optimized.py"
    use_kb: bool = True
    use_live_grounding: bool = True
    use_deep_orchestration: bool = True
    use_tracing: bool = True
    use_guardrails: bool = False
    use_mcp_actions: bool = False
    use_failover_chain: bool = True
    token_cap: int = 512
    framework_pillars: tuple[str, ...] = (
        "Google ADK / LangGraph Deep Agents Orchestration",
        "OpenTelemetry + LangSmith Trace Spans",
        "Pinecone Nexus / Vertex RAG Knowledge Retrieval",
        "Tavily / Google Search Live Grounding",
        "Multi-Provider Failover (Gemini -> Claude -> OpenAI -> Ollama)",
    )
    instruction: str = (
        "You are Aegis Optimized Deep Compliance Auditor. Orchestrate SOP retrieval, regulatory clause mapping, "
        "and reliability-filtered live advisories with full execution tracing and strict token caps."
    )

    def to_dict(self) -> dict[str, object]:
        return {
            "stage_id": self.stage_id,
            "order": self.order,
            "label": self.label,
            "tagline": self.tagline,
            "fork_file": self.fork_file,
            "capabilities": {
                "compiled_kb_retrieval": self.use_kb,
                "live_reliability_grounding": self.use_live_grounding,
                "deep_orchestration": self.use_deep_orchestration,
                "otel_langsmith_tracing": self.use_tracing,
                "hard_guardrails": self.use_guardrails,
                "hitl_jira_mcp": self.use_mcp_actions,
                "multi_provider_failover": self.use_failover_chain,
            },
            "token_cap": self.token_cap,
            "framework_pillars": list(self.framework_pillars),
        }


STAGE_03_OPTIMIZED = _StageDef()
