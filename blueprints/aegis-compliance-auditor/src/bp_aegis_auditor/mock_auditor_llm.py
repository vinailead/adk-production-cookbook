"""Deterministic Aegis Compliance Auditor ADK BaseLlm for $0 offline dual-runtime execution."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from typing import Any

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from pydantic import ConfigDict


class AegisMockLlm(BaseLlm):
    """Offline BaseLlm powering both Google ADK and LangGraph stages at $0 spend."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    provider_label: str = "gemini-2.5-pro (mock)"
    simulated_delay_s: float = 0.005

    @classmethod
    def supported_models(cls) -> list[str]:
        return [r"aegis-mock/.*"]

    def _extract_last_user_text(self, llm_request: LlmRequest) -> tuple[str, int]:
        for idx in range(len(llm_request.contents or []) - 1, -1, -1):
            content = llm_request.contents[idx]
            if content.role == "user" and content.parts:
                texts = [
                    p.text
                    for p in content.parts
                    if getattr(p, "text", None) and not getattr(p, "function_response", None)
                ]
                if texts:
                    return "\n".join(texts).strip(), idx
        return "", -1

    def _extract_tool_responses(self, llm_request: LlmRequest, after_idx: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for content in (llm_request.contents or [])[max(0, after_idx + 1) :]:
            for part in content.parts or []:
                fr = getattr(part, "function_response", None)
                if fr is not None:
                    out.append({"name": getattr(fr, "name", ""), "response": getattr(fr, "response", {})})
        return out

    def _available_tools(self, llm_request: LlmRequest) -> set[str]:
        names: set[str] = set()
        if llm_request.config and llm_request.config.tools:
            for tool in llm_request.config.tools:
                for decl in getattr(tool, "function_declarations", None) or []:
                    if getattr(decl, "name", None):
                        names.add(decl.name)
        return names

    def _format_audit_answer(self, user_text: str, tool_responses: list[dict[str, Any]]) -> str:
        sops: list[dict[str, Any]] = []
        clauses: list[dict[str, Any]] = []
        advisories: list[dict[str, Any]] = []
        filtered_unverified = 0
        proposals: list[dict[str, Any]] = []

        for tr in tool_responses:
            name = tr.get("name", "")
            payload = tr.get("response") or {}
            if not isinstance(payload, dict):
                continue
            if name == "retrieve_sop_and_regulations":
                sops.extend(payload.get("sops", []))
                clauses.extend(payload.get("clauses", []))
            elif name == "search_live_regulatory_advisories":
                advisories.extend(payload.get("advisories", []))
                filtered_unverified += int(payload.get("filtered_unverified_count", 0))
            elif name == "propose_jira_remediation" and payload.get("approval_id"):
                proposals.append(payload)

        if not sops and not clauses and not advisories and not proposals:
            return (
                f"**Audit Verdict: not_determinable ({self.provider_label})**\n"
                f"No verified enterprise SOP or regulatory clause matched \"{user_text}\". "
                "Aegis refuses to fabricate compliance assertions without cited artifacts."
            )

        lines: list[str] = [f"**Aegis Compliance Audit Finding ({self.provider_label}):**"]

        for sop in sops[:2]:
            gap = sop.get("known_gap")
            verdict = "NON-COMPLIANT GAP DETECTED" if gap else "COMPLIANT"
            lines.append(f"- **{sop['sop_id']} ({sop['title']})** — **{verdict}**")
            if gap:
                lines.append(f"  - Gap Evidence: {gap}")
            else:
                lines.append(f"  - Control Summary: {sop['summary']}")

        for cl in clauses[:2]:
            lines.append(
                f"- **Regulatory Requirement `{cl['clause_id']}` ({cl['framework']} · {cl['severity'].upper()})**: "
                f"{cl['requirement_quote']}"
            )

        if advisories:
            lines.append("")
            lines.append("**Live Regulatory Grounding (Reliability-Filtered):**")
            for adv in advisories[:2]:
                lines.append(
                    f"- `{adv['advisory_id']}` [{adv['reliability_tier']}] ({adv['source']}, {adv['published_at']}): "
                    f"{adv['summary']}"
                )
            if filtered_unverified > 0:
                lines.append(
                    f"- *(Filtered out {filtered_unverified} unverified tier-3 web rumor(s) before synthesis.)*"
                )

        if proposals:
            prop = proposals[0]
            lines.append("")
            lines.append(
                f"**Jira Remediation Ticket Proposal (`{prop['approval_id']}` — {prop['status']}):** "
                f"`{prop['sop_id']}` vs `{prop['clause_id']}` ({prop['severity'].upper()}). "
                "No ticket has been filed yet — approve via `POST /approvals/{approval_id}` or in `/play`."
            )

        return "\n".join(lines)

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        user_text, last_idx = self._extract_last_user_text(llm_request)
        tool_responses = self._extract_tool_responses(llm_request, last_idx)
        tools = self._available_tools(llm_request)

        # Stage 01 Prototype has ZERO tools -> deliberately returns an ungrounded heuristic guess!
        if not tools and not tool_responses:
            answer = (
                f"[Prototype Baseline · {self.provider_label}] "
                f"Quick ungrounded assessment for \"{user_text[:110]}\": "
                "Enterprise policies generally look aligned with standard industry practices; "
                "manual legal verification is recommended. (Stage 01 Prototype runs without compiled KB, "
                "live reliability filtering, guardrails, or MCP approval gates.)"
            )
            prompt_tok = max(20, len(user_text.split()) * 2)
            out_tok = max(20, len(answer.split()) * 2)
            yield LlmResponse(
                content=types.Content(role="model", parts=[types.Part(text=answer)]),
                partial=False,
                usage_metadata=types.GenerateContentResponseUsageMetadata(
                    prompt_token_count=prompt_tok,
                    candidates_token_count=out_tok,
                    total_token_count=prompt_tok + out_tok,
                ),
            )
            return

        if tools and not tool_responses:
            calls: list[types.Part] = []
            if "retrieve_sop_and_regulations" in tools:
                calls.append(
                    types.Part(
                        function_call=types.FunctionCall(
                            name="retrieve_sop_and_regulations",
                            args={"query": user_text},
                        )
                    )
                )
            if "search_live_regulatory_advisories" in tools:
                calls.append(
                    types.Part(
                        function_call=types.FunctionCall(
                            name="search_live_regulatory_advisories",
                            args={"query": user_text},
                        )
                    )
                )
            q = user_text.lower()
            if "propose_jira_remediation" in tools and any(
                k in q for k in ("jira", "ticket", "remediation", "file", "propose")
            ):
                sop_id = (
                    "SOP-AI-003"
                    if "sop-ai-003" in q or "ai act" in q
                    else "SOP-INC-006"
                    if "sop-inc-006" in q or "breach" in q
                    else "SOP-PAY-004"
                    if "sop-pay-004" in q or "pci" in q
                    else "SOP-DATA-002"
                )
                clause_id = (
                    "EU-AI-ACT-ART-14"
                    if sop_id == "SOP-AI-003"
                    else "GDPR-ART-33"
                    if sop_id == "SOP-INC-006"
                    else "PCI-DSS-4-REQ-3.3"
                    if sop_id == "SOP-PAY-004"
                    else "GDPR-ART-17"
                )
                calls.append(
                    types.Part(
                        function_call=types.FunctionCall(
                            name="propose_jira_remediation",
                            args={
                                "sop_id": sop_id,
                                "clause_id": clause_id,
                                "severity": "critical",
                                "title": f"Remediate {sop_id} gap against {clause_id}",
                                "remediation_plan": f"Update {sop_id} controls and add automated CI checks to satisfy {clause_id}.",
                            },
                        )
                    )
                )

            if calls:
                yield LlmResponse(
                    content=types.Content(role="model", parts=calls),
                    usage_metadata=types.GenerateContentResponseUsageMetadata(
                        prompt_token_count=max(25, len(user_text.split()) * 2),
                        candidates_token_count=20 * len(calls),
                        total_token_count=max(25, len(user_text.split()) * 2) + 20 * len(calls),
                    ),
                )
                return

        answer = self._format_audit_answer(user_text, tool_responses)
        prompt_tok = max(30, len(user_text.split()) * 3) + len(json.dumps(tool_responses)) // 4
        out_tok = max(20, len(answer.split()) * 2)

        if stream:
            words = answer.split(" ")
            for i in range(0, len(words), 8):
                piece = " ".join(words[i : i + 8]) + (" " if i + 8 < len(words) else "")
                if self.simulated_delay_s > 0:
                    await asyncio.sleep(self.simulated_delay_s)
                yield LlmResponse(
                    content=types.Content(role="model", parts=[types.Part(text=piece)]),
                    partial=True,
                )

        yield LlmResponse(
            content=types.Content(role="model", parts=[types.Part(text=answer)]),
            partial=False,
            usage_metadata=types.GenerateContentResponseUsageMetadata(
                prompt_token_count=prompt_tok,
                candidates_token_count=out_tok,
                total_token_count=prompt_tok + out_tok,
            ),
        )
