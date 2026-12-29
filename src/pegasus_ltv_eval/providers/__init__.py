"""Provider factory for live LLM adapters."""

from __future__ import annotations

from pegasus_ltv_eval.pricing import SpendGuard
from pegasus_ltv_eval.providers.anthropic import AnthropicProvider
from pegasus_ltv_eval.providers.base import LLMProvider
from pegasus_ltv_eval.providers.gemini import GeminiProvider
from pegasus_ltv_eval.providers.openrouter import OpenRouterProvider


def build_provider(
    provider_name: str,
    model: str,
    *,
    timeout_seconds: float = 60.0,
    spend_guard: SpendGuard | None = None,
    thinking_budget: int | None = 0,
) -> LLMProvider:
    name = provider_name.strip().lower()
    if name == "gemini":
        return GeminiProvider(
            model=model,
            timeout_seconds=timeout_seconds,
            spend_guard=spend_guard,
            thinking_budget=thinking_budget,
        )
    if name == "openrouter":
        return OpenRouterProvider(
            model=model,
            timeout_seconds=timeout_seconds,
            spend_guard=spend_guard,
        )
    if name == "anthropic":
        return AnthropicProvider(
            model=model,
            timeout_seconds=timeout_seconds,
            spend_guard=spend_guard,
        )
    raise ValueError(
        f"Unsupported provider '{provider_name}'. Choose from: gemini, openrouter, anthropic."
    )
