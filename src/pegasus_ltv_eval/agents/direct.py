"""Direct single-shot snapshot-only approach (no tools, no repair retry)."""

from __future__ import annotations

import json
import re
import time

from pydantic import ValidationError

from pegasus_ltv_eval.agents.prompts import (
    DIRECT_SYSTEM_PROMPT,
    DIRECT_WITH_HISTORY_SYSTEM_PROMPT,
)
from pegasus_ltv_eval.models import (
    PegasusRecommendation,
    RunMetrics,
    TelemetryCase,
    ToolCallTrace,
)
from pegasus_ltv_eval.pricing import estimate_cost_usd
from pegasus_ltv_eval.providers.base import LLMMessage, LLMProvider
from pegasus_ltv_eval.tools import CaseToolbox, format_snapshot_text

_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.IGNORECASE)


def extract_json_object(text: str) -> str:
    """Strip optional markdown code fences and isolate the outermost JSON object."""
    cleaned = _FENCE_RE.sub("", text.strip()).strip()
    if cleaned.startswith("{") and cleaned.endswith("}"):
        return cleaned
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        return cleaned[start : end + 1]
    return cleaned


def parse_recommendation(raw_text: str) -> tuple[PegasusRecommendation | None, str | None]:
    """Strictly validate JSON output against PegasusRecommendation."""
    try:
        json_str = extract_json_object(raw_text)
        data = json.loads(json_str)
        rec = PegasusRecommendation.model_validate(data)
        return rec, None
    except (json.JSONDecodeError, ValidationError, ValueError) as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:300]}"


def run_direct_agent(
    case: TelemetryCase,
    provider: LLMProvider,
) -> tuple[str, PegasusRecommendation | None, str | None, str, RunMetrics]:
    """Run the direct single-shot baseline on a case snapshot only."""
    snapshot_text = format_snapshot_text(case)
    user_prompt = (
        f"Investigate the following Pegasus LTV telemetry alert using ONLY the snapshot below.\n\n"
        f"{snapshot_text}\n\n"
        "Respond strictly with the required JSON object."
    )
    t0 = time.perf_counter()
    resp = provider.complete(
        system_prompt=DIRECT_SYSTEM_PROMPT,
        messages=[LLMMessage(role="user", text=user_prompt)],
        tools=None,
        json_mode=True,
        temperature=0.0,
        max_output_tokens=1536,
    )
    latency_ms = (time.perf_counter() - t0) * 1000.0
    backoff_ms = resp.backoff_ms
    active_ms = max(0.0, latency_ms - backoff_ms)
    cost = estimate_cost_usd(
        provider.model,
        resp.usage.input_tokens,
        resp.usage.output_tokens,
        resp.usage.cached_tokens,
        resp.usage.thought_tokens,
    )
    rec, parse_err = parse_recommendation(resp.text)
    metrics = RunMetrics(
        latency_ms=round(latency_ms, 2),
        backoff_ms=round(backoff_ms, 2),
        active_latency_ms=round(active_ms, 2),
        input_tokens=resp.usage.input_tokens,
        output_tokens=resp.usage.output_tokens,
        cached_tokens=resp.usage.cached_tokens,
        thought_tokens=resp.usage.thought_tokens,
        est_cost_usd=cost,
        llm_calls=1,
        tool_calls=0,
        repair_triggered=False,
    )
    return resp.text, rec, parse_err, snapshot_text, metrics


def run_direct_with_history_agent(
    case: TelemetryCase,
    provider: LLMProvider,
) -> tuple[str, PegasusRecommendation | None, str | None, list[ToolCallTrace], str, RunMetrics]:
    """Single-shot ablation with all 4 context sources preloaded (no tool loop, no repair)."""
    snapshot_text = format_snapshot_text(case)
    toolbox = CaseToolbox(case)
    preloaded = [
        toolbox.execute("get_event_history", {"subsystem": "all", "window_minutes": 4320}),
        toolbox.execute("get_sensor_baselines", {"subsystem": "all"}),
        toolbox.execute("get_correlated_channels", {"channel_filter": "all"}),
        toolbox.execute("get_maintenance_and_commands", {"subsystem": "all"}),
    ]
    # Mark traces as preloaded context (not agent-invoked tool calls) for honest auditability.
    context_traces = [
        t.model_copy(update={"arguments": {**t.arguments, "preloaded": True}}) for t in preloaded
    ]
    context_block = "\n\n".join(t.result_text for t in context_traces)
    user_prompt = (
        "Investigate the following Pegasus LTV telemetry alert using the snapshot and the "
        "preloaded historical/reference telemetry below.\n\n"
        f"{snapshot_text}\n\n{context_block}\n\n"
        "Respond strictly with the required JSON object."
    )
    t0 = time.perf_counter()
    resp = provider.complete(
        system_prompt=DIRECT_WITH_HISTORY_SYSTEM_PROMPT,
        messages=[LLMMessage(role="user", text=user_prompt)],
        tools=None,
        json_mode=True,
        temperature=0.0,
        max_output_tokens=1536,
    )
    latency_ms = (time.perf_counter() - t0) * 1000.0
    backoff_ms = resp.backoff_ms
    active_ms = max(0.0, latency_ms - backoff_ms)
    cost = estimate_cost_usd(
        provider.model,
        resp.usage.input_tokens,
        resp.usage.output_tokens,
        resp.usage.cached_tokens,
        resp.usage.thought_tokens,
    )
    rec, parse_err = parse_recommendation(resp.text)
    metrics = RunMetrics(
        latency_ms=round(latency_ms, 2),
        backoff_ms=round(backoff_ms, 2),
        active_latency_ms=round(active_ms, 2),
        input_tokens=resp.usage.input_tokens,
        output_tokens=resp.usage.output_tokens,
        cached_tokens=resp.usage.cached_tokens,
        thought_tokens=resp.usage.thought_tokens,
        est_cost_usd=cost,
        llm_calls=1,
        tool_calls=0,
        repair_triggered=False,
    )
    return resp.text, rec, parse_err, context_traces, snapshot_text, metrics
