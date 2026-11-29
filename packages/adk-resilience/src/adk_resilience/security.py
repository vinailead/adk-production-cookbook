"""Input/output sanitization, PII/secret redaction, rate limiting, and security headers."""

from __future__ import annotations

import re
import time
from collections import deque
from typing import Any

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from adk_resilience.errors import InputValidationError, RateLimitExceededError

MAX_INPUT_CHARS = 8_000

_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"AIza[0-9A-Za-z\-_]{20,}"), "[REDACTED_GEMINI_KEY]"),
    (re.compile(r"sk-ant-[0-9A-Za-z\-_]{16,}"), "[REDACTED_ANTHROPIC_KEY]"),
    (re.compile(r"sk-[0-9A-Za-z\-_]{20,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)bearer\s+[0-9A-Za-z\-_.=]{16,}"), "Bearer [REDACTED_TOKEN]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
    (re.compile(r"\b(?:\d[ -]*?){13,16}\b"), "[REDACTED_CARD]"),
]

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def redact_secrets(text: str) -> str:
    """Redact API keys, bearer tokens, SSNs, and payment card numbers from text."""
    redacted = text
    for pattern, replacement in _SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def sanitize_input(message: str, *, max_chars: int = MAX_INPUT_CHARS) -> str:
    """Validate and normalize user prompt input before invoking the agent."""
    if not isinstance(message, str):
        raise InputValidationError("Message must be a string.")
    cleaned = _CONTROL_CHARS_RE.sub("", message).strip()
    if not cleaned:
        raise InputValidationError("Message cannot be empty.")
    if len(cleaned) > max_chars:
        raise InputValidationError(
            f"Message exceeds maximum allowed length of {max_chars} characters."
        )
    return redact_secrets(cleaned)


def sanitize_recursive(value: Any) -> Any:
    """Recursively sanitize nested dicts/lists and strip control chars/secrets."""
    if isinstance(value, str):
        return redact_secrets(_CONTROL_CHARS_RE.sub("", value))
    if isinstance(value, dict):
        return {str(k): sanitize_recursive(v) for k, v in value.items()}
    if isinstance(value, list):
        return [sanitize_recursive(item) for item in value]
    if isinstance(value, tuple):
        return [sanitize_recursive(item) for item in value]
    return value


class InMemoryRateLimiter:
    """Simple sliding-window per-client rate limiter for local & single-instance services."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}

    def check(self, client_key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket = self._hits.setdefault(client_key, deque())
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            raise RateLimitExceededError(
                f"Rate limit exceeded ({self.max_requests} req / {self.window_seconds}s)."
            )
        bucket.append(now)

    def reset(self) -> None:
        self._hits.clear()


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach baseline HTTP security headers to every response."""

    async def dispatch(self, request: Request, call_next: Any) -> Response:
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Cache-Control", "no-store")
        return response
