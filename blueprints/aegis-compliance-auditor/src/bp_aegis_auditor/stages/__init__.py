"""Forkable 4-stage maturity definitions: 01_prototype -> 02_grounded -> 03_optimized -> 04_production."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from bp_aegis_auditor.stages.stage_01_prototype import STAGE_01_PROTOTYPE
from bp_aegis_auditor.stages.stage_02_grounded import STAGE_02_GROUNDED
from bp_aegis_auditor.stages.stage_03_optimized import STAGE_03_OPTIMIZED
from bp_aegis_auditor.stages.stage_04_production import STAGE_04_PRODUCTION


@dataclass(frozen=True)
class StageSpec:
    stage_id: str
    order: int
    label: str
    tagline: str
    fork_file: str
    use_kb: bool
    use_live_grounding: bool
    use_deep_orchestration: bool
    use_tracing: bool
    use_guardrails: bool
    use_mcp_actions: bool
    use_failover_chain: bool
    token_cap: int
    framework_pillars: list[str]
    instruction: str

    def to_dict(self) -> dict[str, Any]:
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
            "framework_pillars": self.framework_pillars,
        }


ALL_STAGES: list[StageSpec] = [
    STAGE_01_PROTOTYPE,
    STAGE_02_GROUNDED,
    STAGE_03_OPTIMIZED,
    STAGE_04_PRODUCTION,
]
STAGES_BY_ID: dict[str, StageSpec] = {s.stage_id: s for s in ALL_STAGES}

__all__ = [
    "ALL_STAGES",
    "STAGES_BY_ID",
    "STAGE_01_PROTOTYPE",
    "STAGE_02_GROUNDED",
    "STAGE_03_OPTIMIZED",
    "STAGE_04_PRODUCTION",
    "StageSpec",
]
