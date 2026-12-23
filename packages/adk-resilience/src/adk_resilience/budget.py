"""In-loop cost and token budget guard across retries and provider failovers."""

from __future__ import annotations

from dataclasses import dataclass, field

from adk_resilience.errors import BudgetExceededError


@dataclass(frozen=True)
class ModelPricing:
    """USD cost per 1M input and output tokens."""

    input_per_1m_usd: float
    output_per_1m_usd: float


DEFAULT_MODEL_PRICING: dict[str, ModelPricing] = {
    "gemini-2.5-flash": ModelPricing(0.15, 0.60),
    "gemini-2.5-pro": ModelPricing(1.25, 5.00),
    "anthropic/claude-sonnet-4-5": ModelPricing(3.00, 15.00),
    "openai/gpt-4o-mini": ModelPricing(0.15, 0.60),
    "openai/gpt-4o": ModelPricing(2.50, 10.00),
    "ollama_chat/llama3.2": ModelPricing(0.0, 0.0),
    "mock/gemini-primary": ModelPricing(0.15, 0.60),
    "mock/claude-fallback": ModelPricing(3.00, 15.00),
    "mock/ollama-local": ModelPricing(0.0, 0.0),
}


@dataclass(frozen=True)
class BudgetSnapshot:
    """Immutable view of spend recorded so far."""

    limit_usd: float
    spent_usd: float
    remaining_usd: float
    input_tokens: int
    output_tokens: int
    attempts: int
    failed_billed_attempts: int

    def to_dict(self) -> dict[str, float | int]:
        return {
            "limit_usd": round(self.limit_usd, 6),
            "spent_usd": round(self.spent_usd, 6),
            "remaining_usd": round(self.remaining_usd, 6),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "attempts": self.attempts,
            "failed_billed_attempts": self.failed_billed_attempts,
        }


@dataclass
class BudgetGuard:
    """Enforces an in-loop USD budget across all LLM attempts (including billed failures)."""

    limit_usd: float = 0.05
    pricing: dict[str, ModelPricing] = field(default_factory=lambda: dict(DEFAULT_MODEL_PRICING))
    spent_usd: float = 0.0
    reserved_usd: float = field(default=0.0, init=False)
    input_tokens: int = 0
    output_tokens: int = 0
    attempts: int = 0
    failed_billed_attempts: int = 0

    def estimate_cost(self, model_name: str, input_tokens: int, output_tokens: int) -> float:
        price = self.pricing.get(model_name, ModelPricing(1.0, 3.0))
        return (max(0, input_tokens) / 1_000_000.0) * price.input_per_1m_usd + (
            max(0, output_tokens) / 1_000_000.0
        ) * price.output_per_1m_usd

    def check_before_call(
        self, model_name: str, estimated_input_tokens: int = 0, estimated_output_tokens: int = 0
    ) -> None:
        """Fail fast before dispatching a call if budget is already exhausted or projected over."""
        projected = (
            self.spent_usd
            + self.reserved_usd
            + self.estimate_cost(model_name, estimated_input_tokens, estimated_output_tokens)
        )
        if self.spent_usd >= self.limit_usd or projected > self.limit_usd:
            raise BudgetExceededError(projected, self.limit_usd)

    def reserve(self, model_name: str, input_tokens: int, output_tokens: int) -> float:
        """Hold the projected cost across awaits in a request-scoped guard."""
        self.check_before_call(model_name, input_tokens, output_tokens)
        amount = self.estimate_cost(model_name, input_tokens, output_tokens)
        self.reserved_usd += amount
        return amount

    def release(self, amount: float) -> None:
        self.reserved_usd = max(0.0, self.reserved_usd - amount)

    def record_usage(
        self,
        model_name: str,
        input_tokens: int,
        output_tokens: int,
        *,
        failed_attempt: bool = False,
    ) -> float:
        """Record tokens/cost immediately after an attempt and enforce cap in-loop."""
        cost = self.estimate_cost(model_name, input_tokens, output_tokens)
        self.spent_usd += cost
        self.input_tokens += max(0, input_tokens)
        self.output_tokens += max(0, output_tokens)
        self.attempts += 1
        if failed_attempt and cost > 0:
            self.failed_billed_attempts += 1
        if self.spent_usd > self.limit_usd:
            raise BudgetExceededError(self.spent_usd, self.limit_usd)
        return cost

    def snapshot(self) -> BudgetSnapshot:
        return BudgetSnapshot(
            limit_usd=self.limit_usd,
            spent_usd=self.spent_usd,
            remaining_usd=max(0.0, self.limit_usd - self.spent_usd - self.reserved_usd),
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            attempts=self.attempts,
            failed_billed_attempts=self.failed_billed_attempts,
        )
