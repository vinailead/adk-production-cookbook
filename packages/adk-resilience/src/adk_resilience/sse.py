"""Typed Server-Sent Events (SSE) serialization helpers."""

from __future__ import annotations

import json
from typing import Any

from adk_resilience.security import sanitize_recursive


def sse_event(event: str, data: dict[str, Any]) -> str:
    """Format a sanitized, JSON-encoded SSE frame."""
    safe_payload = sanitize_recursive(data)
    serialized = json.dumps(safe_payload, ensure_ascii=False)
    return f"event: {event}\ndata: {serialized}\n\n"
