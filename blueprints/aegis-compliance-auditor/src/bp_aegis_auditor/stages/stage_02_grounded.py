"""Stage 02 — Grounded: Adds Pinecone/Vertex compiled KB + Tavily reliability-filtered live grounding."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class _StageDef:
    stage_id: str = "02_grounded"
    order: int = 2
    label: str = "02 · Grounded"
    tagline: str = "Adds compiled SOP/regulatory knowledge retrieval with typed citations + reliability-filtered live advisories."
    fork_file: str = "blueprints/aegis-compliance-auditor/src/bp_aegis_auditor/stages/stage_02_grounded.py"
    use_kb: bool = True
    use_live_grounding: bool = True
    use_deep_orchestration: bool = False
    use_tracing: bool = False
    use_guardrails: bool = False
    use_mcp_actions: bool = False
    use_failover_chain: bool = False
    token_cap: int = 384
    framework_pillars: tuple[str, ...] = (
        "Pinecone Nexus / Vertex RAG Knowledge Retrieval",
        "Tavily / Google Search Live Grounding (Reliability Filter)",
    )
    instruction: str = (
        "You are Aegis Grounded Compliance Auditor. ALWAYS retrieve SOPs & regulatory clauses via "
        "`retrieve_sop_and_regulations` and verify fresh enforcement updates via `search_live_regulatory_advisories`. "
        "Return `not_determinable` if no verified artifact matches."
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


STAGE_02_GROUNDED = _StageDef()
