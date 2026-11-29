"""Configuration and factory helpers to build a ResilientLlm provider chain."""

from __future__ import annotations

from google.adk.models.google_llm import Gemini
from google.adk.models.lite_llm import LiteLlm
from pydantic_settings import BaseSettings, SettingsConfigDict

from adk_resilience.mock_llm import DeterministicMockLlm
from adk_resilience.model_router import CircuitBreaker, ProviderSpec, ResilientLlm
from adk_resilience.observability import MetricsRegistry


class ResilienceSettings(BaseSettings):
    """Shared environment settings for all cookbook services."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    provider_mode: str = "mock"  # "mock" | "live"
    gemini_model: str = "gemini-2.5-flash"
    anthropic_model: str = "anthropic/claude-sonnet-4-5"
    openai_model: str = "openai/gpt-4o-mini"
    ollama_model: str = "ollama_chat/llama3.2"

    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    openai_api_key: str = ""
    ollama_base_url: str = ""

    enable_chaos_headers: bool = True
    circuit_failure_threshold: int = 3
    circuit_cooldown_seconds: float = 30.0
    max_request_budget_usd: float = 0.05
    rate_limit_max_requests: int = 30
    rate_limit_window_seconds: int = 60
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        return [o for o in origins if o != "*"]


def build_resilient_model(
    settings: ResilienceSettings,
    *,
    service_name: str,
    metrics: MetricsRegistry | None = None,
) -> ResilientLlm:
    """Construct an ordered Gemini -> Claude -> OpenAI -> Ollama/Mock ADK ResilientLlm."""
    providers: list[ProviderSpec] = []

    if settings.provider_mode.lower() == "live":
        if settings.gemini_api_key:
            providers.append(
                ProviderSpec(
                    name="gemini",
                    model_id=settings.gemini_model,
                    llm=Gemini(model=settings.gemini_model),
                    tier="primary",
                    supports_native_google_search=True,
                )
            )
        if settings.anthropic_api_key:
            providers.append(
                ProviderSpec(
                    name="claude",
                    model_id=settings.anthropic_model,
                    llm=LiteLlm(model=settings.anthropic_model),
                    tier="fallback-1",
                )
            )
        if settings.openai_api_key:
            providers.append(
                ProviderSpec(
                    name="openai",
                    model_id=settings.openai_model,
                    llm=LiteLlm(model=settings.openai_model),
                    tier="fallback-2",
                )
            )
        if settings.ollama_base_url:
            providers.append(
                ProviderSpec(
                    name="ollama",
                    model_id=settings.ollama_model,
                    llm=LiteLlm(
                        model=settings.ollama_model,
                        api_base=settings.ollama_base_url,
                    ),
                    tier="fallback-local",
                )
            )

    # Always provide deterministic zero-spend mock tiers in mock mode (or if no live keys exist)
    if not providers:
        providers = [
            ProviderSpec(
                name="gemini",
                model_id="mock/gemini-primary",
                llm=DeterministicMockLlm(
                    model="mock/gemini-primary", provider_label="gemini-2.5-flash (mock)"
                ),
                tier="primary",
                supports_native_google_search=True,
            ),
            ProviderSpec(
                name="claude",
                model_id="mock/claude-fallback",
                llm=DeterministicMockLlm(
                    model="mock/claude-fallback",
                    provider_label="anthropic/claude-sonnet-4-5 (mock fallback)",
                ),
                tier="fallback-1",
            ),
            ProviderSpec(
                name="ollama",
                model_id="mock/ollama-local",
                llm=DeterministicMockLlm(
                    model="mock/ollama-local",
                    provider_label="ollama/llama3.2 (mock local fallback)",
                ),
                tier="fallback-local",
            ),
        ]

    return ResilientLlm(
        model="resilient/cloudpulse-router",
        providers=providers,
        circuit_breaker=CircuitBreaker(
            failure_threshold=settings.circuit_failure_threshold,
            cooldown_seconds=settings.circuit_cooldown_seconds,
        ),
        service_name=service_name,
        metrics=metrics,
        enable_chaos=settings.enable_chaos_headers,
    )
