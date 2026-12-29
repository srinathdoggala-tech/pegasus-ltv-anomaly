"""Provider-agnostic LLM interface for tool calling and structured completion."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol


@dataclass(frozen=True)
class ToolCallRequest:
    call_id: str
    name: str
    arguments: dict[str, Any]
    raw_part: dict[str, Any] | None = None


@dataclass(frozen=True)
class ToolResultMessage:
    call_id: str
    name: str
    content: str


@dataclass(frozen=True)
class LLMMessage:
    role: Literal["user", "assistant", "tool"]
    text: str = ""
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    tool_results: list[ToolResultMessage] = field(default_factory=list)


@dataclass(frozen=True)
class LLMUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    thought_tokens: int = 0


@dataclass(frozen=True)
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    usage: LLMUsage = field(default_factory=LLMUsage)
    latency_ms: float = 0.0
    backoff_ms: float = 0.0
    raw_stop_reason: str = ""


class LLMProvider(Protocol):
    provider_name: str
    model: str

    def complete(
        self,
        *,
        system_prompt: str,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]] | None = None,
        json_mode: bool = False,
        temperature: float = 0.0,
        max_output_tokens: int = 2048,
    ) -> LLMResponse: ...
