"""Stage 01 — Prototype: Minimal single-agent baseline (forkable starting point)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class _StageDef:
    stage_id: str = "01_prototype"
    order: int = 1
    label: str = "01 · Prototype"
    tagline: str = "Minimal single-agent baseline — fast to fork, no KB, no live search, no guardrails, single primary model."
    fork_file: str = "blueprints/aegis-compliance-auditor/src/bp_aegis_auditor/stages/stage_01_prototype.py"
    use_kb: bool = False
    use_live_grounding: bool = False
    use_deep_orchestration: bool = False
    use_tracing: bool = False
    use_guardrails: bool = False
    use_mcp_actions: bool = False
    use_failover_chain: bool = False
    token_cap: int = 256
    framework_pillars: tuple[str, ...] = ("Single LlmAgent / Single-Node Graph",)
    instruction: str = (
        "You are an early prototype compliance assistant. Answer the user's audit question directly."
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


STAGE_01_PROTOTYPE = _StageDef()
