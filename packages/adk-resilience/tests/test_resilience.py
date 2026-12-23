"""Offline unit and chaos tests for adk_resilience ($0 API spend)."""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
from adk_resilience.budget import BudgetGuard
from adk_resilience.chaos import ChaosContext
from adk_resilience.errors import (
    AllProvidersExhaustedError,
    BudgetExceededError,
    InputValidationError,
    NonRetriableProviderError,
    ProviderCallError,
    RateLimitExceededError,
)
from adk_resilience.mock_llm import DeterministicMockLlm
from adk_resilience.model_router import (
    CircuitBreaker,
    ProviderFailoverEvent,
    ProviderSpec,
    ResilientLlm,
)
from adk_resilience.observability import MetricsRegistry
from adk_resilience.runtime_context import RequestRunContext, RunContextScope
from adk_resilience.security import (
    InMemoryRateLimiter,
    redact_secrets,
    sanitize_input,
    sanitize_recursive,
)
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from pydantic import ConfigDict


class _FailingLlm(BaseLlm):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    exc_to_raise: Exception

    @classmethod
    def supported_models(cls) -> list[str]:
        return [r"fail/.*"]

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        raise self.exc_to_raise
        yield  # pragma: no cover


def _make_request(text: str = "What is our SLA uptime?") -> LlmRequest:
    return LlmRequest(contents=[types.Content(role="user", parts=[types.Part(text=text)])])


async def test_retriable_503_triggers_failover_and_metrics() -> None:
    metrics = MetricsRegistry("test-svc")
    failover_events: list[ProviderFailoverEvent] = []
    router = ResilientLlm(
        model="resilient/test",
        providers=[
            ProviderSpec(
                name="gemini",
                model_id="mock/gemini-primary",
                llm=_FailingLlm(
                    model="fail/gemini",
                    exc_to_raise=ProviderCallError("gemini", "503 unavailable", status_code=503),
                ),
                tier="primary",
            ),
            ProviderSpec(
                name="claude",
                model_id="mock/claude-fallback",
                llm=DeterministicMockLlm(model="mock/claude-fallback", provider_label="claude-mock"),
                tier="fallback-1",
            ),
        ],
        metrics=metrics,
        service_name="test-svc",
    )

    budget = BudgetGuard(limit_usd=0.05)
    ctx = RequestRunContext(budget_guard=budget, on_failover=failover_events.append)
    with RunContextScope(ctx):
        responses = [r async for r in router.generate_content_async(_make_request())]

    assert len(responses) == 1
    assert ctx.provider_used == "claude"
    assert len(failover_events) == 1
    assert failover_events[0].from_provider == "gemini"
    assert failover_events[0].to_provider == "claude"
    assert failover_events[0].reason == "http_503"
    assert budget.attempts == 1
    assert b"adk_provider_failovers_total" in metrics.render_prometheus()


async def test_non_retriable_400_does_not_failover() -> None:
    fallback_called = False

    class _SpyLlm(DeterministicMockLlm):
        async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False):
            nonlocal fallback_called
            fallback_called = True
            async for item in super().generate_content_async(llm_request, stream=stream):
                yield item

    router = ResilientLlm(
        model="resilient/test",
        providers=[
            ProviderSpec(
                name="gemini",
                model_id="mock/gemini-primary",
                llm=_FailingLlm(
                    model="fail/gemini",
                    exc_to_raise=NonRetriableProviderError("gemini", "bad schema", status_code=400),
                ),
                tier="primary",
            ),
            ProviderSpec(
                name="claude",
                model_id="mock/claude-fallback",
                llm=_SpyLlm(model="mock/claude-fallback"),
                tier="fallback-1",
            ),
        ],
    )

    with pytest.raises(NonRetriableProviderError):
        _ = [r async for r in router.generate_content_async(_make_request())]

    assert fallback_called is False


async def test_circuit_breaker_opens_and_skips_unhealthy_provider() -> None:
    cb = CircuitBreaker(failure_threshold=2, cooldown_seconds=60.0)
    router = ResilientLlm(
        model="resilient/test",
        circuit_breaker=cb,
        providers=[
            ProviderSpec(
                name="gemini",
                model_id="mock/gemini-primary",
                llm=_FailingLlm(
                    model="fail/gemini",
                    exc_to_raise=ProviderCallError("gemini", "429 rate limited", status_code=429),
                ),
                tier="primary",
            ),
            ProviderSpec(
                name="claude",
                model_id="mock/claude-fallback",
                llm=DeterministicMockLlm(model="mock/claude-fallback"),
                tier="fallback-1",
            ),
        ],
    )

    for _ in range(2):
        _ = [r async for r in router.generate_content_async(_make_request())]

    assert cb.is_open("gemini") is True
    # Third call skips gemini immediately via circuit_open
    _ = [r async for r in router.generate_content_async(_make_request())]
    assert router.last_failover_events[0].reason == "circuit_open"


async def test_chaos_header_forces_primary_failover() -> None:
    router = ResilientLlm(
        model="resilient/test",
        enable_chaos=True,
        providers=[
            ProviderSpec(
                name="gemini",
                model_id="mock/gemini-primary",
                llm=DeterministicMockLlm(model="mock/gemini-primary", provider_label="gemini"),
                tier="primary",
            ),
            ProviderSpec(
                name="claude",
                model_id="mock/claude-fallback",
                llm=DeterministicMockLlm(model="mock/claude-fallback", provider_label="claude"),
                tier="fallback-1",
            ),
        ],
    )

    with ChaosContext("gemini"):
        _ = [r async for r in router.generate_content_async(_make_request())]

    assert router.last_provider_used == "claude"
    assert len(router.last_failover_events) == 1
    assert router.last_failover_events[0].reason == "http_503"


async def test_all_providers_exhausted_raises_typed_error() -> None:
    router = ResilientLlm(
        model="resilient/test",
        enable_chaos=True,
        providers=[
            ProviderSpec(
                name="gemini",
                model_id="mock/gemini-primary",
                llm=DeterministicMockLlm(model="mock/gemini-primary"),
                tier="primary",
            ),
            ProviderSpec(
                name="claude",
                model_id="mock/claude-fallback",
                llm=DeterministicMockLlm(model="mock/claude-fallback"),
                tier="fallback-1",
            ),
        ],
    )

    with ChaosContext("gemini,claude"), pytest.raises(AllProvidersExhaustedError) as exc_info:
        _ = [r async for r in router.generate_content_async(_make_request())]

    assert len(exc_info.value.failures) == 2


async def test_in_loop_budget_guard_counts_billed_failed_attempts() -> None:
    router = ResilientLlm(
        model="resilient/test",
        providers=[
            ProviderSpec(
                name="gemini",
                model_id="mock/claude-fallback",
                llm=_FailingLlm(
                    model="fail/gemini",
                    exc_to_raise=ProviderCallError(
                        "gemini",
                        "503 after billing tokens",
                        status_code=503,
                        billed_input_tokens=500_000,
                        billed_output_tokens=0,
                    ),
                ),
                tier="primary",
            ),
            ProviderSpec(
                name="claude",
                model_id="mock/claude-fallback",
                llm=DeterministicMockLlm(model="mock/claude-fallback"),
                tier="fallback-1",
            ),
        ],
    )

    # 500k input tokens on claude pricing ($3/1M) = $1.50 > $0.01 cap -> halts in-loop!
    budget = BudgetGuard(limit_usd=0.01)
    with RunContextScope(RequestRunContext(budget_guard=budget)), pytest.raises(BudgetExceededError):
        _ = [r async for r in router.generate_content_async(_make_request())]

    assert budget.failed_billed_attempts == 1


def test_security_redaction_and_recursive_sanitization() -> None:
    payload = {
        "msg": "Key AIzaSyDummySecretValue1234567890123 and sk-ant-secretvalue1234567890",
        "nested": [{"ssn": "123-45-6789", "ctrl": "hello\x00world"}],
    }
    clean = sanitize_recursive(payload)
    assert "[REDACTED_GEMINI_KEY]" in clean["msg"]
    assert "[REDACTED_ANTHROPIC_KEY]" in clean["msg"]
    assert clean["nested"][0]["ssn"] == "[REDACTED_SSN]"
    assert clean["nested"][0]["ctrl"] == "helloworld"
    assert "AIzaSy" not in redact_secrets(payload["msg"])

    with pytest.raises(InputValidationError):
        sanitize_input("   \x00  ")


def test_rate_limiter_enforces_window() -> None:
    limiter = InMemoryRateLimiter(max_requests=2, window_seconds=60)
    limiter.check("client-a")
    limiter.check("client-a")
    with pytest.raises(RateLimitExceededError):
        limiter.check("client-a")


def test_budget_reserves_the_output_and_releases_exact_boundary() -> None:
    guard = BudgetGuard()
    guard.limit_usd = guard.estimate_cost("openai/gpt-4o", 100, 512)
    amount = guard.reserve("openai/gpt-4o", 100, 512)
    assert guard.snapshot().remaining_usd == 0
    with pytest.raises(BudgetExceededError):
        guard.reserve("openai/gpt-4o", 1, 1)
    guard.release(amount)
    assert guard.snapshot().remaining_usd == guard.limit_usd


@pytest.mark.parametrize(("text", "output_limit"), [("abc" * 10000, 1), ("hi", 10000)])
async def test_over_budget_request_stops_before_dispatch(text: str, output_limit: int) -> None:
    guard = BudgetGuard(limit_usd=0.001)
    router = ResilientLlm(
        model="resilient/test",
        providers=[
            ProviderSpec(
                name="mock",
                model_id="mock/gemini-primary",
                llm=DeterministicMockLlm(model="mock/gemini-primary"),
                tier="primary",
            )
        ],
    )
    request = _make_request(text)
    request.config.max_output_tokens = output_limit
    with RunContextScope(RequestRunContext(budget_guard=guard)), pytest.raises(BudgetExceededError):
        _ = [r async for r in router.generate_content_async(request)]
    assert guard.attempts == 0
    assert guard.reserved_usd == 0
