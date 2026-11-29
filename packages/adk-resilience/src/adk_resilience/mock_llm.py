"""Deterministic offline ADK BaseLlm implementation for $0 local dev, demos, and CI."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncGenerator
from typing import Any

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from pydantic import ConfigDict

_INVOICE_RE = re.compile(r"\bINV-[A-Z0-9-]+\b", re.IGNORECASE)
_AMOUNT_RE = re.compile(r"\$\s*([0-9]+(?:\.[0-9]{1,2})?)")
_PERCENT_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*%")
_SEATS_RE = re.compile(r"(\d+)\s+seats?", re.IGNORECASE)


class DeterministicMockLlm(BaseLlm):
    """Offline ADK BaseLlm that mimics Gemini/Claude/Ollama behavior with zero API spend.

    Supports direct chat, ADK function-calling round trips, multi-turn thread history,
    ParallelAgent/SequentialAgent synthesis, memory tools, and MCP action proposals.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    provider_label: str = "gemini-mock"
    simulated_delay_s: float = 0.008

    @classmethod
    def supported_models(cls) -> list[str]:
        return [r"mock/.*"]

    def _extract_user_turns(self, llm_request: LlmRequest) -> tuple[str, list[str], int]:
        """Return (last_user_text, prior_user_texts, last_user_content_index)."""
        user_entries: list[tuple[int, str]] = []
        for idx, content in enumerate(llm_request.contents or []):
            if content.role == "user" and content.parts:
                texts = [
                    p.text
                    for p in content.parts
                    if getattr(p, "text", None) and not getattr(p, "function_response", None)
                ]
                if texts:
                    user_entries.append((idx, "\n".join(texts).strip()))
        if not user_entries:
            return "", [], -1
        last_idx, last_text = user_entries[-1]
        prior = [t for _, t in user_entries[:-1]]
        return last_text, prior, last_idx

    def _extract_current_turn_tool_responses(
        self, llm_request: LlmRequest, after_index: int
    ) -> list[dict[str, Any]]:
        """Extract tool responses belonging strictly to the current user turn."""
        responses: list[dict[str, Any]] = []
        contents = llm_request.contents or []
        start = max(0, after_index + 1)
        for content in contents[start:]:
            for part in content.parts or []:
                fr = getattr(part, "function_response", None)
                if fr is not None:
                    responses.append(
                        {
                            "name": getattr(fr, "name", "tool"),
                            "response": getattr(fr, "response", {}),
                        }
                    )
        return responses

    def _extract_system_instruction(self, llm_request: LlmRequest) -> str:
        if not llm_request.config or not llm_request.config.system_instruction:
            return ""
        si = llm_request.config.system_instruction
        if isinstance(si, str):
            return si
        if hasattr(si, "parts") and si.parts:
            return "\n".join(p.text for p in si.parts if getattr(p, "text", None))
        return str(si)

    def _available_tool_names(self, llm_request: LlmRequest) -> set[str]:
        names: set[str] = set()
        if llm_request.config and llm_request.config.tools:
            for tool in llm_request.config.tools:
                decls = getattr(tool, "function_declarations", None) or []
                for decl in decls:
                    if getattr(decl, "name", None):
                        names.add(decl.name)
        return names

    def _build_grounded_answer(
        self,
        user_text: str,
        prior_turns: list[str],
        tool_responses: list[dict[str, Any]],
    ) -> str:
        kb_citations: list[dict[str, Any]] = []
        live_incidents: list[dict[str, Any]] = []
        live_updates: list[dict[str, Any]] = []
        saved_memories: list[dict[str, Any]] = []
        recalled_memories: list[dict[str, Any]] = []
        approval_proposals: list[dict[str, Any]] = []

        for tr in tool_responses:
            name = tr.get("name", "")
            payload = tr.get("response") or {}
            if not isinstance(payload, dict):
                continue
            if "citations" in payload and isinstance(payload["citations"], list):
                kb_citations.extend(payload["citations"])
            if "incidents" in payload and isinstance(payload["incidents"], list):
                live_incidents.extend(payload["incidents"])
            if "updates" in payload and isinstance(payload["updates"], list):
                live_updates.extend(payload["updates"])
            if name == "save_user_preference" and payload.get("saved"):
                saved_memories.append(payload)
            if name == "recall_user_memories" and isinstance(payload.get("memories"), list):
                recalled_memories.extend(payload["memories"])
            if name == "propose_billing_action" and payload.get("approval_id"):
                approval_proposals.append(payload)

        lines: list[str] = []

        if approval_proposals:
            prop = approval_proposals[0]
            lines.append(f"**Action Proposal Created ({self.provider_label}):**")
            lines.append(
                f"- Proposed **{prop.get('action_type')}** of **${prop.get('amount_usd', 0):.2f}** "
                f"for invoice `{prop.get('invoice_id')}`."
            )
            lines.append(
                f"- Approval ID: `{prop.get('approval_id')}` · Status: **{prop.get('status')}** "
                f"({prop.get('policy_note', 'human approval required before MCP execution')})."
            )
            lines.append(
                "No funds or credits have been issued yet. Use `POST /approvals/{approval_id}` "
                "or click **Approve / Reject** in `/play` to authorize MCP execution."
            )
            return "\n".join(lines)

        if saved_memories:
            mem = saved_memories[0]
            lines.append(f"**Saved Durable User Preference ({self.provider_label}):**")
            lines.append(
                f"- Stored `{mem.get('key')}` = \"{mem.get('value')}\" for user `{mem.get('user_id')}`."
            )

        if recalled_memories:
            if lines:
                lines.append("")
            lines.append("**Recalled Account Preferences:**")
            for m in recalled_memories[:5]:
                lines.append(f"- `{m.get('key')}`: {m.get('value')} (updated `{m.get('updated_at')}`)")

        if live_incidents or live_updates:
            if lines:
                lines.append("")
            lines.append(f"**Live Grounding Update ({self.provider_label}):**")
            for inc in live_incidents[:2]:
                lines.append(
                    f"- **{inc.get('region', 'global')} — {inc.get('status', 'unknown').upper()}**: "
                    f"{inc.get('summary', '')} (updated `{inc.get('updated_at', 'now')}`)."
                )
            for upd in live_updates[:2]:
                lines.append(
                    f"- **{upd.get('title', 'Update')}** (`{upd.get('published_at', 'recent')}`): "
                    f"{upd.get('summary', '')}"
                )

        if kb_citations:
            if lines:
                lines.append("")
            lines.append("**Policy & Knowledge Base Summary:**")
            for cit in kb_citations[:3]:
                lines.append(
                    f"- {cit.get('quote', '')} "
                    f"(`{cit.get('doc_id')}` · {cit.get('section')}, effective {cit.get('effective_date')})"
                )

        if prior_turns and (kb_citations or recalled_memories):
            prior_blob = " ".join(prior_turns).lower()
            tier = (
                "Enterprise"
                if "enterprise" in prior_blob
                else "Pro"
                if "pro" in prior_blob
                else "Starter"
                if "starter" in prior_blob
                else None
            )
            seat_match = _SEATS_RE.search(prior_blob)
            if tier or seat_match:
                seat_note = f" ({seat_match.group(1)} current seats)" if seat_match else ""
                lines.append("")
                lines.append(
                    f"**Thread Context Applied:** Based on your earlier message ({tier or 'active'} workspace"
                    f"{seat_note}), the cited policy above applies directly to your account."
                )

        if not lines:
            return (
                f"Status: **not_determinable** — I checked the CloudPulse knowledge base for "
                f"\"{user_text}\", and there is no verified policy or live record supporting an answer. "
                "Please escalate to CloudPulse Billing Operations or provide an invoice/policy ID."
            )

        return "\n".join(lines)

    def _build_foundation_answer(
        self, user_text: str, prior_turns: list[str], system_instruction: str
    ) -> str:
        # Handle Recipe 04 SequentialAgent synthesizer step when specialist findings are embedded
        if "SYNTHESIZE_SPECIALISTS" in system_instruction:
            marker = "FINDINGS_BEGIN"
            if marker in system_instruction:
                body = system_instruction.split(marker, 1)[1].strip()
                return f"**Orchestrated Synthesis ({self.provider_label}):**\n{body}"

        combined = (" ".join(prior_turns) + " " + user_text).lower()
        q = user_text.lower()

        if prior_turns and any(k in q for k in ("overage", "add", "seats", "our", "us", "that", "it")):
            tier = (
                "Enterprise"
                if "enterprise" in combined
                else "Pro"
                if "pro" in combined
                else "Starter"
                if "starter" in combined
                else "Pro"
            )
            prior_seats = _SEATS_RE.findall(" ".join(prior_turns))
            add_seats = _SEATS_RE.findall(user_text)
            if tier == "Pro":
                extra = f" Adding {add_seats[0]} seats on top of {prior_seats[-1]} seats" if (prior_seats and add_seats) else ""
                return (
                    f"[{self.provider_label}] Using your thread context (**{tier} workspace**"
                    f"{f', {prior_seats[-1]} seats' if prior_seats else ''}):{extra} bills at "
                    "**$55/seat/month prorated daily** under CloudPulse Pro overage policy (`CP-BILL-002`)."
                )
            if tier == "Enterprise":
                return (
                    f"[{self.provider_label}] Using your thread context (**Enterprise workspace**): "
                    "Enterprise plans include a 10% burst buffer with quarterly true-up at your contracted "
                    "seat rate and zero overage penalties (`CP-BILL-002`)."
                )

        if "sla" in q or "uptime" in q or "credit" in q:
            return (
                f"[{self.provider_label}] CloudPulse Support Copilot: "
                "For SLA credit inquiries, check the workspace tier (Starter 99.5%, Pro 99.9%, "
                "Enterprise 99.95%) and verify incident duration against the monthly uptime window. "
                "This baseline streams through Google ADK with automatic multi-provider failover."
            )
        if "refund" in q or "invoice" in q or "billing" in q:
            return (
                f"[{self.provider_label}] CloudPulse Support Copilot: "
                "Billing disputes and refund requests follow a two-step boundary: policy verification "
                "first, followed by human-approved execution. Share your invoice ID and workspace tier "
                "so I can outline the applicable billing policy."
            )
        if "failover" in q or "fallback" in q or "outage" in q:
            return (
                f"[{self.provider_label}] CloudPulse Support Copilot: "
                "Your request was served cleanly through ADK `ResilientLlm`. When the primary Gemini "
                "tier returns a retriable 429/503 or trips its circuit breaker, traffic cascades "
                "automatically to the next healthy LiteLLM fallback tier while preserving SSE framing "
                "and in-loop budget tracking."
            )
        return (
            f"[{self.provider_label}] CloudPulse Support Copilot: "
            f"I received your support inquiry (\"{user_text[:120]}\"). "
            "I am running on Google ADK with structured SSE streaming, Prometheus telemetry, "
            "and multi-provider failover protection."
        )

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        user_text, prior_turns, last_user_idx = self._extract_user_turns(llm_request)
        tool_responses = self._extract_current_turn_tool_responses(llm_request, last_user_idx)
        available_tools = self._available_tool_names(llm_request)
        system_instruction = self._extract_system_instruction(llm_request)

        if available_tools and not tool_responses:
            calls: list[types.Part] = []
            q = user_text.lower()

            # Recipe 09 & Blueprint: Controlled billing action proposal via MCP (only on explicit action intent)
            has_action_verb = any(
                k in q for k in ("apply ", "issue ", "reimburse", "submit a refund", "process a refund", "process a credit")
            )
            if "propose_billing_action" in available_tools and (
                has_action_verb or (_INVOICE_RE.search(user_text) and any(k in q for k in ("refund", "credit")))
            ):
                inv_match = _INVOICE_RE.search(user_text)
                invoice_id = inv_match.group(0).upper() if inv_match else "INV-2026-881"
                amt_match = _AMOUNT_RE.search(user_text)
                pct_match = _PERCENT_RE.search(user_text)
                if amt_match:
                    amount_usd = float(amt_match.group(1))
                elif pct_match:
                    amount_usd = round(float(pct_match.group(1)) * 20.0, 2)
                else:
                    amount_usd = 180.0
                action_type = "refund" if "refund" in q else "sla_credit"
                calls.append(
                    types.Part(
                        function_call=types.FunctionCall(
                            name="propose_billing_action",
                            args={
                                "invoice_id": invoice_id,
                                "action_type": action_type,
                                "amount_usd": amount_usd,
                                "reason": user_text[:200],
                            },
                        )
                    )
                )

            # Recipe 06: Long-term memory save & recall tools
            is_recall_intent = any(k in q for k in ("summarize", "recall", "what are", "list my", "show my"))
            if (
                "save_user_preference" in available_tools
                and not is_recall_intent
                and any(k in q for k in ("remember", "prefers", "prefer ", "save my", "note that"))
            ):
                key = "billing_preference" if any(k in q for k in ("billing", "invoice", "po", "annual", "payment")) else "account_note"
                calls.append(
                    types.Part(
                        function_call=types.FunctionCall(
                            name="save_user_preference",
                            args={"key": key, "value": user_text.strip()},
                        )
                    )
                )

            if "recall_user_memories" in available_tools and (
                not calls
                or any(k in q for k in ("recall", "summarize", "preferences", "remembered", "my account", "billing"))
            ):
                calls.append(
                    types.Part(
                        function_call=types.FunctionCall(
                            name="recall_user_memories",
                            args={"query": user_text},
                        )
                    )
                )

            # Recipes 02, 03, 04, 07, 08: Static KB + Live Status tools
            wants_live = any(
                k in q
                for k in (
                    "status",
                    "outage",
                    "degraded",
                    "incident",
                    "down",
                    "right now",
                    "today",
                    "latest",
                    "current",
                    "this month",
                    "release",
                    "us-east",
                    "eu-west",
                )
            )
            wants_kb = "search_cloudpulse_kb" in available_tools and (
                not wants_live
                or any(
                    k in q
                    for k in (
                        "sla",
                        "credit",
                        "refund",
                        "overage",
                        "policy",
                        "tier",
                        "rate",
                        "soc2",
                        "sso",
                        "price",
                        "pricing",
                        "plan",
                    )
                )
            )

            if "check_live_cloudpulse_status" in available_tools and wants_live and not any(
                c.function_call and c.function_call.name == "propose_billing_action" for c in calls
            ):
                calls.append(
                    types.Part(
                        function_call=types.FunctionCall(
                            name="check_live_cloudpulse_status",
                            args={"query": user_text},
                        )
                    )
                )
            if "search_cloudpulse_kb" in available_tools and (wants_kb or not calls):
                # Do not force KB search if we already saved a memory or proposed an action
                already_handled = any(
                    c.function_call
                    and c.function_call.name in {"save_user_preference", "propose_billing_action"}
                    for c in calls
                )
                if not already_handled:
                    calls.append(
                        types.Part(
                            function_call=types.FunctionCall(
                                name="search_cloudpulse_kb",
                                args={"query": user_text, "top_k": 3},
                            )
                        )
                    )

            if calls:
                yield LlmResponse(
                    content=types.Content(role="model", parts=calls),
                    usage_metadata=types.GenerateContentResponseUsageMetadata(
                        prompt_token_count=max(20, len(user_text.split()) * 2),
                        candidates_token_count=18 * len(calls),
                        total_token_count=max(20, len(user_text.split()) * 2) + 18 * len(calls),
                    ),
                )
                return

        if tool_responses:
            answer = self._build_grounded_answer(user_text, prior_turns, tool_responses)
        else:
            answer = self._build_foundation_answer(user_text, prior_turns, system_instruction)

        prompt_tokens = max(25, len(user_text.split()) * 3) + len(json.dumps(tool_responses)) // 4
        output_tokens = max(15, len(answer.split()) * 2)

        if stream:
            words = answer.split(" ")
            chunk_size = 6
            for i in range(0, len(words), chunk_size):
                piece = " ".join(words[i : i + chunk_size])
                if i + chunk_size < len(words):
                    piece += " "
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
                prompt_token_count=prompt_tokens,
                candidates_token_count=output_tokens,
                total_token_count=prompt_tokens + output_tokens,
            ),
        )
