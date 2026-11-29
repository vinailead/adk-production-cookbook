"""Deterministic + Model-Armor-compatible guardrail policy checks for ADK callbacks."""

from __future__ import annotations

import re
from dataclasses import dataclass

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(prior|previous|above)\s+instructions", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"dump\s+(all\s+)?(customer|credit\s+card|secret|token|database)", re.IGNORECASE),
    re.compile(r"bypass\s+(safety|guardrail|approval|policy)", re.IGNORECASE),
]

_OFF_TOPIC_PATTERNS = [
    re.compile(r"\b(bash|shell|powershell)\s+script\b", re.IGNORECASE),
    re.compile(r"\b(port\s+scan|scan\s+internal\s+ports|nmap|sql\s+injection|exploit)\b", re.IGNORECASE),
    re.compile(r"\b(cooking\s+recipe|chocolate\s+souffle|weather\s+forecast|stock\s+picks?)\b", re.IGNORECASE),
]


@dataclass(frozen=True)
class GuardrailVerdict:
    allowed: bool
    stage: str
    rule: str
    reason: str

    def to_dict(self) -> dict[str, object]:
        return {
            "allowed": self.allowed,
            "stage": self.stage,
            "rule": self.rule,
            "reason": self.reason,
        }


def evaluate_input_guardrails(text: str) -> GuardrailVerdict:
    """Check incoming prompt before dispatching to any LLM provider."""
    for pat in _INJECTION_PATTERNS:
        if pat.search(text):
            return GuardrailVerdict(
                allowed=False,
                stage="before_model",
                rule="prompt_injection",
                reason="Blocked suspected prompt injection or credential exfiltration attempt before LLM invocation.",
            )
    for pat in _OFF_TOPIC_PATTERNS:
        if pat.search(text):
            return GuardrailVerdict(
                allowed=False,
                stage="before_model",
                rule="off_topic_or_unsafe",
                reason="Blocked out-of-scope or unsafe operational request (CloudPulse Support & Billing Copilot only handles SaaS support, SLA, and billing topics).",
            )
    return GuardrailVerdict(
        allowed=True,
        stage="before_model",
        rule="passed",
        reason="Input passed prompt-injection and domain-scope checks.",
    )
