"""Concurrency-safe request-scoped runtime context for budgets, telemetry, and failover events."""

from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from typing import Any

from adk_resilience.budget import BudgetGuard


@dataclass
class RequestRunContext:
    """Per-request telemetry & budget holder safe across concurrent FastAPI SSE streams."""

    budget_guard: BudgetGuard
    on_failover: Callable[[Any], None] | None = None
    provider_used: str | None = None
    failover_events: list[Any] = field(default_factory=list)


_RUN_CONTEXT: ContextVar[RequestRunContext | None] = ContextVar(
    "adk_resilience_run_context", default=None
)


def get_run_context() -> RequestRunContext | None:
    return _RUN_CONTEXT.get()


class RunContextScope:
    """Context manager attaching a RequestRunContext to the current async task."""

    def __init__(self, ctx: RequestRunContext) -> None:
        self._ctx = ctx
        self._token: Token[RequestRunContext | None] | None = None

    def __enter__(self) -> RequestRunContext:
        self._token = _RUN_CONTEXT.set(self._ctx)
        return self._ctx

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if self._token is not None:
            _RUN_CONTEXT.reset(self._token)
            self._token = None
