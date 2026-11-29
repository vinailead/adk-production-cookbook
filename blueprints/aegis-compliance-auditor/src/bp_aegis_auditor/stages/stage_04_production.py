"""Stage 04 — Production: Full ADLC hardened auditor with Guardrails, HITL Jira MCP, Failover & Simulation."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class _StageDef:
    stage_id: str = "04_production"
    order: int = 4
    label: str = "04 · Production"
    tagline: str = "Production-ready auditor: adds zero-token Guardrails, human-approved Jira MCP remediation, multi-provider failover & CI simulation."
    fork_file: str = "blueprints/aegis-compliance-auditor/src/bp_aegis_auditor/stages/stage_04_production.py"
    use_kb: bool = True
    use_live_grounding: bool = True
    use_deep_orchestration: bool = True
    use_tracing: bool = True
    use_guardrails: bool = True
    use_mcp_actions: bool = True
    use_failover_chain: bool = True
    token_cap: int = 512
    framework_pillars: tuple[str, ...] = (
        "Google ADK / LangGraph Deep Agents + OTel/LangSmith",
        "Pinecone Nexus / Vertex RAG Knowledge Retrieval",
        "Tavily / Google Search Live Grounding (Reliability Filter)",
        "Guardrails AI / ADK Callbacks + Pre-Launch Simulation",
        "Human-Approved Jira MCP Remediation + Multi-Provider Failover",
    )
    instruction: str = (
        "You are Aegis Production Compliance Auditor. Enforce zero-token pre-model guardrails, cite compiled SOP "
        "and regulatory clauses, verify reliability-filtered live advisories, and propose Jira remediation tickets "
        "strictly through `propose_jira_remediation` awaiting human sign-off."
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


STAGE_04_PRODUCTION = _StageDef()
