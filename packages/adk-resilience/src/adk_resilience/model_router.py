"""Multi-provider ADK BaseLlm router with retriable-only failover and circuit breaking."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass, field
from typing import Any

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from pydantic import ConfigDict, Field

from adk_resilience.budget import BudgetGuard
from adk_resilience.chaos import get_simulated_failure_providers
from adk_resilience.errors import (
    AllProvidersExhaustedError,
    BudgetExceededError,
    NonRetriableProviderError,
    ProviderCallError,
)
from adk_resilience.observability import MetricsRegistry
from adk_resilience.runtime_context import get_run_context

RETRIABLE_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})
NON_RETRIABLE_STATUS_CODES = frozenset({400, 401, 403, 404, 422})


@dataclass(frozen=True)
class ProviderFailoverEvent:
    """Structured failover telemetry record emitted on SSE and metrics."""

    from_provider: str
    to_provider: str
    reason: str
    attempt: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "from_provider": self.from_provider,
            "to_provider": self.to_provider,
            "reason": self.reason,
            "attempt": self.attempt,
        }


@dataclass
class ProviderSpec:
    """Single provider entry in the fallback chain."""

    name: str
    model_id: str
    llm: BaseLlm
    tier: str = "fallback"
    supports_native_google_search: bool = False


@dataclass
class _ProviderCircuitState:
    consecutive_failures: int = 0
    open_until_monotonic: float = 0.0
    last_error: str | None = None
    total_successes: int = 0
    total_failures: int = 0


@dataclass
class CircuitBreaker:
    """Per-provider circuit breaker with configurable threshold and cooldown."""

    failure_threshold: int = 3
    cooldown_seconds: float = 30.0
    _states: dict[str, _ProviderCircuitState] = field(default_factory=dict)

    def _get(self, provider: str) -> _ProviderCircuitState:
        return self._states.setdefault(provider, _ProviderCircuitState())

    def is_open(self, provider: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        state = self._get(provider)
        if state.open_until_monotonic > now:
            return True
        if state.open_until_monotonic > 0.0 and now >= state.open_until_monotonic:
            # Cooldown expired -> half-open probe allowed
            state.open_until_monotonic = 0.0
            state.consecutive_failures = 0
        return False

    def record_success(self, provider: str) -> None:
        state = self._get(provider)
        state.consecutive_failures = 0
        state.open_until_monotonic = 0.0
        state.last_error = None
        state.total_successes += 1

    def record_failure(self, provider: str, reason: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        state = self._get(provider)
        state.consecutive_failures += 1
        state.total_failures += 1
        state.last_error = reason[:180]
        if state.consecutive_failures >= self.failure_threshold:
            state.open_until_monotonic = now + self.cooldown_seconds
            return True
        return False

    def snapshot(self, providers: list[ProviderSpec]) -> list[dict[str, Any]]:
        now = time.monotonic()
        result: list[dict[str, Any]] = []
        for spec in providers:
            state = self._get(spec.name)
            open_remaining = max(0.0, state.open_until_monotonic - now)
            result.append(
                {
                    "name": spec.name,
                    "model_id": spec.model_id,
                    "tier": spec.tier,
                    "state": "open" if open_remaining > 0 else "closed",
                    "cooldown_remaining_s": round(open_remaining, 2),
                    "consecutive_failures": state.consecutive_failures,
                    "total_successes": state.total_successes,
                    "total_failures": state.total_failures,
                    "last_error": state.last_error,
                    "supports_native_google_search": spec.supports_native_google_search,
                }
            )
        return result


def classify_exception(provider: str, exc: Exception) -> tuple[bool, str]:
    """Return (is_retriable, short_reason) for an upstream provider exception."""
    if isinstance(exc, BudgetExceededError):
        return False, "budget_exceeded"
    if isinstance(exc, NonRetriableProviderError):
        return False, f"http_{exc.status_code}_non_retriable"
    if isinstance(exc, ProviderCallError):
        if exc.status_code in NON_RETRIABLE_STATUS_CODES:
            return False, f"http_{exc.status_code}_non_retriable"
        code = exc.status_code or "retriable"
        return True, f"http_{code}"

    status_code = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if isinstance(status_code, int):
        if status_code in NON_RETRIABLE_STATUS_CODES:
            return False, f"http_{status_code}_non_retriable"
        if status_code in RETRIABLE_STATUS_CODES:
            return True, f"http_{status_code}"

    msg = str(exc).lower()
    if any(tok in msg for tok in ("400", "invalid argument", "bad request", "schema")):
        return False, "client_400_error"
    if any(tok in msg for tok in ("429", "rate limit", "quota", "resource_exhausted", "too many requests")):
        return True, "rate_limit_429"
    if any(tok in msg for tok in ("503", "502", "504", "500", "unavailable", "timeout", "timed out")):
        return True, "upstream_5xx_or_timeout"
    return True, f"{type(exc).__name__}"


class ResilientLlm(BaseLlm):
    """Google ADK BaseLlm implementing ordered multi-provider failover and budget enforcement."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    providers: list[ProviderSpec] = Field(default_factory=list)
    circuit_breaker: CircuitBreaker = Field(default_factory=CircuitBreaker)
    service_name: str = "adk-cookbook"
    metrics: MetricsRegistry | None = None
    enable_chaos: bool = False
    active_budget_guard: BudgetGuard | None = None
    on_failover: Callable[[ProviderFailoverEvent], None] | None = None
    last_provider_used: str | None = None
    last_failover_events: list[ProviderFailoverEvent] = Field(default_factory=list)

    @classmethod
    def supported_models(cls) -> list[str]:
        return [r"resilient/.*"]

    def provider_health(self) -> list[dict[str, Any]]:
        return self.circuit_breaker.snapshot(self.providers)

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        if not self.providers:
            raise AllProvidersExhaustedError([{"provider": "none", "reason": "No providers configured"}])

        run_ctx = get_run_context()
        budget_guard = run_ctx.budget_guard if run_ctx is not None else self.active_budget_guard
        self.last_failover_events = []
        failures: list[dict[str, str]] = []
        simulated_failures = get_simulated_failure_providers() if self.enable_chaos else frozenset()
        attempt = 0

        for idx, spec in enumerate(self.providers):
            next_spec = self.providers[idx + 1] if idx + 1 < len(self.providers) else None

            if self.circuit_breaker.is_open(spec.name):
                reason = "circuit_open"
                failures.append({"provider": spec.name, "reason": reason})
                if next_spec is not None:
                    self._emit_failover(spec.name, next_spec.name, reason, attempt, run_ctx)
                continue

            attempt += 1

            # In-loop budget pre-check before dispatching to upstream provider
            reservation = 0.0
            if budget_guard is not None:
                # Use a conservative byte estimate for the serialized prompt and tool schemas.
                # Estimate unspecified output without changing the provider’s generation settings.
                config = llm_request.config
                output_limit = config.max_output_tokens or 512
                payload = {
                    "contents": [c.model_dump(exclude_none=True) for c in llm_request.contents],
                    "config": config.model_dump(exclude_none=True),
                }
                input_estimate = len(json.dumps(payload, default=str, ensure_ascii=False).encode())
                reservation = budget_guard.reserve(spec.model_id, input_estimate, output_limit)

            try:
                if spec.name.lower() in simulated_failures or (
                    spec.tier == "primary" and "primary" in simulated_failures
                ):
                    raise ProviderCallError(
                        spec.name,
                        "Simulated 503 outage via X-Simulate-Provider-Failure header",
                        status_code=503,
                    )

                yielded_any = False
                final_usage_in = 0
                final_usage_out = 0

                async for response in spec.llm.generate_content_async(llm_request, stream=stream):
                    yielded_any = True
                    usage = getattr(response, "usage_metadata", None)
                    if usage is not None:
                        final_usage_in = getattr(usage, "prompt_token_count", 0) or 0
                        final_usage_out = getattr(usage, "candidates_token_count", 0) or 0
                    yield response

                if not yielded_any:
                    raise ProviderCallError(spec.name, "Empty response stream from provider", status_code=502)

                # Record in-loop usage & cost immediately after success
                if budget_guard is not None and (final_usage_in or final_usage_out):
                    cost = budget_guard.record_usage(
                        spec.model_id, final_usage_in, final_usage_out, failed_attempt=False
                    )
                    if self.metrics is not None and cost > 0:
                        self.metrics.budget_spend_usd.labels(
                            service=self.service_name, provider=spec.name
                        ).inc(cost)

                self.circuit_breaker.record_success(spec.name)
                self.last_provider_used = spec.name
                if run_ctx is not None:
                    run_ctx.provider_used = spec.name
                if self.metrics is not None:
                    self.metrics.provider_calls.labels(
                        service=self.service_name, provider=spec.name, outcome="success"
                    ).inc()
                return

            except BudgetExceededError:
                raise

            except Exception as exc:
                # Account for any billed tokens on a failed attempt before failing over
                if (
                    budget_guard is not None
                    and isinstance(exc, ProviderCallError)
                    and (exc.billed_input_tokens or exc.billed_output_tokens)
                ):
                    cost = budget_guard.record_usage(
                        spec.model_id,
                        exc.billed_input_tokens,
                        exc.billed_output_tokens,
                        failed_attempt=True,
                    )
                    if self.metrics is not None and cost > 0:
                        self.metrics.budget_spend_usd.labels(
                            service=self.service_name, provider=spec.name
                        ).inc(cost)

                is_retriable, reason = classify_exception(spec.name, exc)
                if self.metrics is not None:
                    self.metrics.provider_calls.labels(
                        service=self.service_name,
                        provider=spec.name,
                        outcome="non_retriable_error" if not is_retriable else "retriable_error",
                    ).inc()

                if not is_retriable:
                    if isinstance(exc, NonRetriableProviderError):
                        raise
                    raise NonRetriableProviderError(spec.name, reason) from exc

                self.circuit_breaker.record_failure(spec.name, reason)
                failures.append({"provider": spec.name, "reason": reason})
                if next_spec is not None:
                    self._emit_failover(spec.name, next_spec.name, reason, attempt, run_ctx)

            finally:
                if budget_guard is not None:
                    budget_guard.release(reservation)

        raise AllProvidersExhaustedError(failures)

    def _emit_failover(
        self,
        from_provider: str,
        to_provider: str,
        reason: str,
        attempt: int,
        run_ctx: Any | None = None,
    ) -> None:
        event = ProviderFailoverEvent(
            from_provider=from_provider,
            to_provider=to_provider,
            reason=reason,
            attempt=attempt,
        )
        self.last_failover_events.append(event)
        if run_ctx is not None:
            run_ctx.failover_events.append(event)
        if self.metrics is not None:
            self.metrics.provider_failovers.labels(
                service=self.service_name,
                from_provider=from_provider,
                to_provider=to_provider,
                reason=reason,
            ).inc()
        callback = (
            run_ctx.on_failover
            if run_ctx is not None and run_ctx.on_failover is not None
            else self.on_failover
        )
        if callback is not None:
            callback(event)
