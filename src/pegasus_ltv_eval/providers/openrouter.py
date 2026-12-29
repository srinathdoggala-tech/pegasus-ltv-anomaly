"""Optional OpenRouter Chat Completions provider adapter."""

from __future__ import annotations

import json
import os
import time
from typing import Any

import httpx

from pegasus_ltv_eval.pricing import SpendGuard, estimate_cost_usd
from pegasus_ltv_eval.providers.base import LLMMessage, LLMResponse, LLMUsage, ToolCallRequest


def _to_openai_messages(system_prompt: str, messages: list[LLMMessage]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for msg in messages:
        if msg.role == "user":
            out.append({"role": "user", "content": msg.text})
        elif msg.role == "assistant":
            entry: dict[str, Any] = {"role": "assistant", "content": msg.text or ""}
            if msg.tool_calls:
                entry["tool_calls"] = [
                    {
                        "id": tc.call_id,
                        "type": "function",
                        "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
                    }
                    for tc in msg.tool_calls
                ]
            out.append(entry)
        elif msg.role == "tool":
            for tr in msg.tool_results:
                out.append({"role": "tool", "tool_call_id": tr.call_id, "content": tr.content})
    return out


class OpenRouterProvider:
    provider_name = "openrouter"

    def __init__(
        self,
        model: str = "anthropic/claude-sonnet-4",
        *,
        api_key: str | None = None,
        timeout_seconds: float = 60.0,
        spend_guard: SpendGuard | None = None,
    ) -> None:
        self.model = model
        self._api_key = api_key or os.environ.get("OPENROUTER_API_KEY", "")
        if not self._api_key:
            raise RuntimeError("OPENROUTER_API_KEY is not set.")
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
        if self._spend_guard is not None:
            self._spend_guard.check_before_call()

        body: dict[str, Any] = {
            "model": self.model,
            "messages": _to_openai_messages(system_prompt, messages),
            "temperature": temperature,
            "max_tokens": max_output_tokens,
        }
        if json_mode and not tools:
            body["response_format"] = {"type": "json_object"}
        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t["name"],
                        "description": t["description"],
                        "parameters": t["parameters"],
                    },
                }
                for t in tools
            ]

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "X-Title": "pegasus-ltv-anomaly-eval",
        }
        t0 = time.perf_counter()
        with httpx.Client(timeout=self._timeout) as client:
            resp = client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers=headers,
                json=body,
            )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        if resp.status_code >= 400:
            raise RuntimeError(f"OpenRouter HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        choice = data["choices"][0]
        msg = choice["message"]
        tool_calls: list[ToolCallRequest] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc["function"]
            raw_args = fn.get("arguments", "{}")
            parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            tool_calls.append(
                ToolCallRequest(call_id=tc["id"], name=fn["name"], arguments=parsed_args)
            )
        u = data.get("usage") or {}
        usage = LLMUsage(
            input_tokens=int(u.get("prompt_tokens", 0)),
            output_tokens=int(u.get("completion_tokens", 0)),
        )
        if self._spend_guard is not None:
            self._spend_guard.record(
                estimate_cost_usd(self.model, usage.input_tokens, usage.output_tokens)
            )
        return LLMResponse(
            text=str(msg.get("content") or "").strip(),
            tool_calls=tool_calls,
            usage=usage,
            latency_ms=round(elapsed_ms, 2),
            raw_stop_reason=str(choice.get("finish_reason", "")),
        )
