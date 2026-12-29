"""Optional Anthropic Messages API provider adapter."""

from __future__ import annotations

import os
import time
from typing import Any

import httpx

from pegasus_ltv_eval.pricing import SpendGuard, estimate_cost_usd
from pegasus_ltv_eval.providers.base import LLMMessage, LLMResponse, LLMUsage, ToolCallRequest


def _to_anthropic_messages(messages: list[LLMMessage]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for msg in messages:
        if msg.role == "user":
            out.append({"role": "user", "content": msg.text})
        elif msg.role == "assistant":
            blocks: list[dict[str, Any]] = []
            if msg.text:
                blocks.append({"type": "text", "text": msg.text})
            for tc in msg.tool_calls:
                blocks.append(
                    {"type": "tool_use", "id": tc.call_id, "name": tc.name, "input": tc.arguments}
                )
            out.append({"role": "assistant", "content": blocks})
        elif msg.role == "tool":
            blocks = [
                {"type": "tool_result", "tool_use_id": tr.call_id, "content": tr.content}
                for tr in msg.tool_results
            ]
            out.append({"role": "user", "content": blocks})
    return out


class AnthropicProvider:
    provider_name = "anthropic"

    def __init__(
        self,
        model: str = "claude-sonnet-4-20250514",
        *,
        api_key: str | None = None,
        timeout_seconds: float = 60.0,
        spend_guard: SpendGuard | None = None,
    ) -> None:
        self.model = model
        self._api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        if not self._api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set.")
        self._timeout = timeout_seconds
        self._spend_guard = spend_guard

    def complete(
        self,
        *,
        system_prompt: str,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]] | None = None,
        json_mode: bool = False,
        temperature: float = 0.0,
        max_output_tokens: int = 2048,
    ) -> LLMResponse:
        del json_mode  # Enforced via prompt instruction on Anthropic Messages API
        if self._spend_guard is not None:
            self._spend_guard.check_before_call()

        body: dict[str, Any] = {
            "model": self.model,
            "system": system_prompt,
            "messages": _to_anthropic_messages(messages),
            "temperature": temperature,
            "max_tokens": max_output_tokens,
        }
        if tools:
            body["tools"] = [
                {
                    "name": t["name"],
                    "description": t["description"],
                    "input_schema": t["parameters"],
                }
                for t in tools
            ]
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        t0 = time.perf_counter()
        with httpx.Client(timeout=self._timeout) as client:
            resp = client.post("https://api.anthropic.com/v1/messages", headers=headers, json=body)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        if resp.status_code >= 400:
            raise RuntimeError(f"Anthropic HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        texts: list[str] = []
        tool_calls: list[ToolCallRequest] = []
        for blk in data.get("content") or []:
            if blk.get("type") == "text":
                texts.append(blk["text"])
            elif blk.get("type") == "tool_use":
                tool_calls.append(
                    ToolCallRequest(
                        call_id=blk["id"],
                        name=blk["name"],
                        arguments=dict(blk.get("input") or {}),
                    )
                )
        u = data.get("usage") or {}
        usage = LLMUsage(
            input_tokens=int(u.get("input_tokens", 0)),
            output_tokens=int(u.get("output_tokens", 0)),
            cached_tokens=int(u.get("cache_read_input_tokens", 0)),
        )
        if self._spend_guard is not None:
            self._spend_guard.record(
                estimate_cost_usd(
                    self.model, usage.input_tokens, usage.output_tokens, usage.cached_tokens
                )
            )
        return LLMResponse(
            text="\n".join(texts).strip(),
            tool_calls=tool_calls,
            usage=usage,
            latency_ms=round(elapsed_ms, 2),
            raw_stop_reason=str(data.get("stop_reason", "")),
        )
