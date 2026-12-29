"""Native Google Gemini REST provider with function calling and exact usage tracking."""

from __future__ import annotations

import os
import re
import threading
import time
from typing import Any

import httpx

from pegasus_ltv_eval.pricing import SpendGuard, estimate_cost_usd
from pegasus_ltv_eval.providers.base import (
    LLMMessage,
    LLMResponse,
    LLMUsage,
    ToolCallRequest,
)

_RETRY_DELAY_RE = re.compile(r'"retryDelay"\s*:\s*"([0-9.]+)s"')
_GLOBAL_RATE_LOCK = threading.Lock()
_LAST_CALL_TS = 0.0


def _pace_request(min_interval_s: float) -> float:
    """Sleep to honor minimum inter-request spacing; return milliseconds slept."""
    global _LAST_CALL_TS
    if min_interval_s <= 0:
        return 0.0
    with _GLOBAL_RATE_LOCK:
        now = time.monotonic()
        wait = (_LAST_CALL_TS + min_interval_s) - now
        slept_ms = 0.0
        if wait > 0:
            time.sleep(wait)
            slept_ms = wait * 1000.0
        _LAST_CALL_TS = time.monotonic()
        return slept_ms


def _parse_retry_delay_s(resp_text: str, attempt: int) -> float:
    m = _RETRY_DELAY_RE.search(resp_text)
    if m:
        try:
            return min(68.0, float(m.group(1)) + 1.5)
        except ValueError:
            pass
    return min(60.0, 4.0 * (2**attempt))


def _to_gemini_contents(messages: list[LLMMessage]) -> list[dict[str, Any]]:
    contents: list[dict[str, Any]] = []
    for msg in messages:
        if msg.role == "user":
            contents.append({"role": "user", "parts": [{"text": msg.text}]})
        elif msg.role == "assistant":
            parts: list[dict[str, Any]] = []
            if msg.text:
                parts.append({"text": msg.text})
            for tc in msg.tool_calls:
                if tc.raw_part is not None:
                    # Preserve Gemini 3.x thoughtSignature and original part structure verbatim.
                    parts.append(tc.raw_part)
                else:
                    parts.append({"functionCall": {"name": tc.name, "args": tc.arguments}})
            contents.append({"role": "model", "parts": parts})
        elif msg.role == "tool":
            parts = [
                {
                    "functionResponse": {
                        "name": tr.name,
                        "response": {"content": tr.content},
                    }
                }
                for tr in msg.tool_results
            ]
            contents.append({"role": "user", "parts": parts})
    return contents


class GeminiProvider:
    provider_name = "gemini"

    def __init__(
        self,
        model: str = "gemini-3.5-flash-lite",
        *,
        api_key: str | None = None,
        timeout_seconds: float = 60.0,
        spend_guard: SpendGuard | None = None,
        thinking_budget: int | None = 0,
    ) -> None:
        self.model = model
        self._api_key = api_key or os.environ.get("GEMINI_API_KEY", "")
        if not self._api_key:
            raise RuntimeError("GEMINI_API_KEY is not set.")
        self._timeout = timeout_seconds
        self._spend_guard = spend_guard
        self._thinking_budget = thinking_budget
        self._base_url = "https://generativelanguage.googleapis.com/v1beta"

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

        gen_cfg: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": max_output_tokens,
        }
        if json_mode and not tools:
            gen_cfg["responseMimeType"] = "application/json"
        if self._thinking_budget is not None and "2.5" in self.model:
            gen_cfg["thinkingConfig"] = {"thinkingBudget": self._thinking_budget}

        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": _to_gemini_contents(messages),
            "generationConfig": gen_cfg,
        }
        if tools:
            body["tools"] = [{"functionDeclarations": tools}]
            body["toolConfig"] = {"functionCallingConfig": {"mode": "AUTO"}}

        url = f"{self._base_url}/models/{self.model}:generateContent"
        headers = {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}

        last_err: Exception | None = None
        total_backoff_ms = 0.0
        for attempt in range(6):
            total_backoff_ms += _pace_request(1.2)
            t0 = time.perf_counter()
            try:
                with httpx.Client(timeout=self._timeout) as client:
                    resp = client.post(url, headers=headers, json=body)
                elapsed_ms = (time.perf_counter() - t0) * 1000.0
                if resp.status_code in (429, 500, 502, 503, 504):
                    text_snip = resp.text[:400]
                    if resp.status_code == 429 and "PerDay" in resp.text:
                        raise RuntimeError(f"Gemini daily quota exhausted: {text_snip}")
                    delay_s = _parse_retry_delay_s(resp.text, attempt)
                    last_err = RuntimeError(f"Gemini HTTP {resp.status_code}: {text_snip}")
                    time.sleep(delay_s)
                    total_backoff_ms += delay_s * 1000.0
                    continue
                if resp.status_code >= 400:
                    raise RuntimeError(f"Gemini HTTP {resp.status_code}: {resp.text[:400]}")
                data = resp.json()
                return self._parse_response(data, elapsed_ms, total_backoff_ms)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_err = exc
                delay_s = min(20.0, 2.0 * (2**attempt))
                time.sleep(delay_s)
                total_backoff_ms += delay_s * 1000.0

        raise RuntimeError(f"Gemini API failed after retries: {last_err}")

    def _parse_response(
        self,
        data: dict[str, Any],
        latency_ms: float,
        backoff_ms: float = 0.0,
    ) -> LLMResponse:
        candidates = data.get("candidates") or []
        if not candidates:
            raise RuntimeError(f"Gemini returned no candidates: {str(data)[:300]}")
        cand = candidates[0]
        parts = (cand.get("content") or {}).get("parts") or []

        texts: list[str] = []
        tool_calls: list[ToolCallRequest] = []
        for idx, part in enumerate(parts):
            if "thought" in part and part.get("thought") is True:
                # Internal thought part; preserved via raw_part when paired with functionCall.
                continue
            if "text" in part and part["text"]:
                texts.append(part["text"])
            elif "functionCall" in part:
                fc = part["functionCall"]
                tool_calls.append(
                    ToolCallRequest(
                        call_id=f"fc_{idx}_{fc.get('name', 'tool')}",
                        name=str(fc.get("name", "")),
                        arguments=dict(fc.get("args") or {}),
                        raw_part=dict(part),
                    )
                )

        meta = data.get("usageMetadata") or {}
        usage = LLMUsage(
            input_tokens=int(meta.get("promptTokenCount", 0)),
            output_tokens=int(meta.get("candidatesTokenCount", 0)),
            cached_tokens=int(meta.get("cachedContentTokenCount", 0)),
            thought_tokens=int(meta.get("thoughtsTokenCount", 0)),
        )
        if self._spend_guard is not None:
            self._spend_guard.record(
                estimate_cost_usd(
                    self.model,
                    usage.input_tokens,
                    usage.output_tokens,
                    usage.cached_tokens,
                    usage.thought_tokens,
                )
            )
        return LLMResponse(
            text="\n".join(texts).strip(),
            tool_calls=tool_calls,
            usage=usage,
            latency_ms=round(latency_ms, 2),
            backoff_ms=round(backoff_ms, 2),
            raw_stop_reason=str(cand.get("finishReason", "")),
        )
