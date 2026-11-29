"""Request-scoped chaos fault injection for deterministic failover testing."""

from __future__ import annotations

from contextvars import ContextVar, Token

_SIMULATED_FAILURES: ContextVar[frozenset[str]] = ContextVar(
    "adk_resilience_simulated_failures", default=frozenset()
)


def parse_chaos_header(header_value: str | None) -> frozenset[str]:
    """Parse a comma-separated list of provider names to fail (e.g. 'gemini,claude')."""
    if not header_value:
        return frozenset()
    items = [part.strip().lower() for part in header_value.split(",") if part.strip()]
    return frozenset(items)


def set_simulated_failure_providers(providers: frozenset[str]) -> Token[frozenset[str]]:
    return _SIMULATED_FAILURES.set(providers)


def reset_simulated_failure_providers(token: Token[frozenset[str]]) -> None:
    _SIMULATED_FAILURES.reset(token)


def get_simulated_failure_providers() -> frozenset[str]:
    return _SIMULATED_FAILURES.get()


class ChaosContext:
    """Context manager for scoped provider fault injection in tests or request handlers."""

    def __init__(self, providers: str | frozenset[str] | set[str] | None) -> None:
        if isinstance(providers, str):
            self._providers = parse_chaos_header(providers)
        elif providers:
            self._providers = frozenset(p.strip().lower() for p in providers if p.strip())
        else:
            self._providers = frozenset()
        self._token: Token[frozenset[str]] | None = None

    def __enter__(self) -> ChaosContext:
        self._token = set_simulated_failure_providers(self._providers)
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if self._token is not None:
            reset_simulated_failure_providers(self._token)
            self._token = None
