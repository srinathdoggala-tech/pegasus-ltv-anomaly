"""Public token pricing table and cumulative spend guard."""

from __future__ import annotations

import threading
from dataclasses import dataclass


@dataclass(frozen=True)
class ModelPrice:
    input_per_1m_usd: float
    output_per_1m_usd: float
    cached_input_per_1m_usd: float
    source: str


# Public list rates verified December 2026 (USD per 1M tokens).
# Thought/reasoning tokens are billed at the output rate on Gemini 2.5/3.x models.
MODEL_PRICES: dict[str, ModelPrice] = {
    "gemini-3.5-flash-lite": ModelPrice(
        input_per_1m_usd=0.30,
        output_per_1m_usd=2.50,
        cached_input_per_1m_usd=0.03,
        source="Google Gemini API pricing (standard paid tier)",
    ),
    "gemini-3.5-flash": ModelPrice(
        input_per_1m_usd=1.50,
        output_per_1m_usd=9.00,
        cached_input_per_1m_usd=0.15,
        source="Google Gemini API pricing (standard paid tier)",
    ),
    "gemini-2.5-flash": ModelPrice(
        input_per_1m_usd=0.30,
        output_per_1m_usd=2.50,
        cached_input_per_1m_usd=0.03,
        source="Google Gemini API pricing (standard paid tier)",
    ),
    "gemini-2.5-flash-lite": ModelPrice(
        input_per_1m_usd=0.10,
        output_per_1m_usd=0.40,
        cached_input_per_1m_usd=0.01,
        source="Google Gemini API pricing (standard paid tier)",
    ),
    "gemini-2.5-pro": ModelPrice(
        input_per_1m_usd=1.25,
        output_per_1m_usd=10.00,
        cached_input_per_1m_usd=0.125,
        source="Google Gemini API pricing (<=200k prompt tier)",
    ),
    "anthropic/claude-sonnet-4": ModelPrice(
        input_per_1m_usd=3.00,
        output_per_1m_usd=15.00,
        cached_input_per_1m_usd=0.30,
        source="Anthropic / OpenRouter public list rate",
    ),
    "claude-sonnet-4-20250514": ModelPrice(
        input_per_1m_usd=3.00,
        output_per_1m_usd=15.00,
        cached_input_per_1m_usd=0.30,
        source="Anthropic API public list rate",
    ),
}

_FALLBACK_PRICE = ModelPrice(
    input_per_1m_usd=0.30,
    output_per_1m_usd=2.50,
    cached_input_per_1m_usd=0.03,
    source="Fallback estimate (unrecognized model ID; update MODEL_PRICES)",
)


def get_model_price(model: str) -> ModelPrice:
    key = model.strip().lower()
    if key in MODEL_PRICES:
        return MODEL_PRICES[key]
    for prefix, price in MODEL_PRICES.items():
        if key.startswith(prefix):
            return price
    return _FALLBACK_PRICE


def estimate_cost_usd(
    model: str,
    input_tokens: int,
    output_tokens: int,
    cached_tokens: int = 0,
    thought_tokens: int = 0,
) -> float:
    price = get_model_price(model)
    billable_uncached_in = max(0, input_tokens - cached_tokens)
    billable_out = max(0, output_tokens) + max(0, thought_tokens)
    cost = (
        (billable_uncached_in / 1_000_000) * price.input_per_1m_usd
        + (max(0, cached_tokens) / 1_000_000) * price.cached_input_per_1m_usd
        + (billable_out / 1_000_000) * price.output_per_1m_usd
    )
    return round(cost, 8)


class SpendCapExceededError(RuntimeError):
    """Raised when cumulative run spend reaches the configured cap."""


class SpendGuard:
    """Thread-safe in-process spend cap tracker."""

    def __init__(self, max_spend_usd: float) -> None:
        if max_spend_usd <= 0:
            raise ValueError("max_spend_usd must be positive")
        self.max_spend_usd = max_spend_usd
        self._spent_usd = 0.0
        self._lock = threading.Lock()

    @property
    def spent_usd(self) -> float:
        with self._lock:
            return self._spent_usd

    def check_before_call(self) -> None:
        with self._lock:
            if self._spent_usd >= self.max_spend_usd:
                raise SpendCapExceededError(
                    f"Spend cap reached: ${self._spent_usd:.4f} >= ${self.max_spend_usd:.4f}"
                )

    def record(self, amount_usd: float) -> None:
        with self._lock:
            self._spent_usd += max(0.0, amount_usd)
