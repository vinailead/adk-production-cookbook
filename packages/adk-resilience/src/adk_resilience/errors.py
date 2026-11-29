"""Typed domain exceptions for provider routing, budgets, and safety."""

from __future__ import annotations


class ProviderCallError(RuntimeError):
    """Retriable upstream provider error (e.g., 429, 500, 502, 503, 504, timeout)."""

    def __init__(
        self,
        provider: str,
        message: str,
        *,
        status_code: int | None = None,
        billed_input_tokens: int = 0,
        billed_output_tokens: int = 0,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code
        self.billed_input_tokens = billed_input_tokens
        self.billed_output_tokens = billed_output_tokens


class NonRetriableProviderError(RuntimeError):
    """Non-retriable client/schema error (e.g., HTTP 400) that must NOT trigger failover."""

    def __init__(self, provider: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code


class AllProvidersExhaustedError(RuntimeError):
    """Raised when every configured provider in the fallback chain failed or was open-circuit."""

    def __init__(self, failures: list[dict[str, str]]) -> None:
        summary = "; ".join(f"{f['provider']}: {f['reason']}" for f in failures)
        super().__init__(f"All providers exhausted: {summary}")
        self.failures = failures


class BudgetExceededError(RuntimeError):
    """Raised in-loop when estimated spend would exceed or has exceeded the configured cap."""

    def __init__(self, spent_usd: float, limit_usd: float) -> None:
        super().__init__(
            f"Budget cap exceeded: spent ${spent_usd:.6f} >= limit ${limit_usd:.6f}"
        )
        self.spent_usd = spent_usd
        self.limit_usd = limit_usd


class RateLimitExceededError(RuntimeError):
    """Raised when a client exceeds the configured request rate limit."""


class InputValidationError(ValueError):
    """Raised when user input fails sanitization or policy checks."""
