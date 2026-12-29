"""Structured tool-using workflow with typed output validation and citation grounding gate."""

from __future__ import annotations

import time

from pegasus_ltv_eval.agents.direct import parse_recommendation
from pegasus_ltv_eval.agents.prompts import STRUCTURED_SYSTEM_PROMPT
from pegasus_ltv_eval.grounding import verify_citations
from pegasus_ltv_eval.models import (
    PegasusRecommendation,
    RunMetrics,
    TelemetryCase,
    ToolCallTrace,
)
from pegasus_ltv_eval.pricing import estimate_cost_usd
from pegasus_ltv_eval.providers.base import LLMMessage, LLMProvider, ToolResultMessage
from pegasus_ltv_eval.tools import TOOL_SPECS, CaseToolbox, format_snapshot_text


def run_structured_agent(
    case: TelemetryCase,
    provider: LLMProvider,
    *,
    max_llm_calls: int = 6,
    max_repairs: int = 1,
) -> tuple[str, PegasusRecommendation | None, str | None, list[ToolCallTrace], str, RunMetrics]:
    """Run the structured tool-using agent with citation grounding and 1-shot self-repair."""
    snapshot_text = format_snapshot_text(case)
    toolbox = CaseToolbox(case)

    messages: list[LLMMessage] = [
        LLMMessage(
            role="user",
            text=(
                "Investigate the following Pegasus LTV telemetry alert. Retrieve event history, "
                "baselines, correlated channels, and maintenance/command records using your tools "
                "before returning your final typed JSON recommendation.\n\n"
                f"{snapshot_text}"
            ),
        )
    ]

    total_in = 0
    total_out = 0
    total_cached = 0
    total_thought = 0
    total_backoff_ms = 0.0
    llm_calls = 0
    repairs = 0
    final_text = ""
    rec: PegasusRecommendation | None = None
    parse_err: str | None = None

    t0 = time.perf_counter()

    while llm_calls < max_llm_calls:
        # After tools are gathered (or on last step), omit tools only when forcing final JSON?
        # Keep tools available until last allowed turn so model controls investigation naturally.
        allow_tools = llm_calls < (max_llm_calls - 1)
        resp = provider.complete(
            system_prompt=STRUCTURED_SYSTEM_PROMPT,
            messages=messages,
            tools=TOOL_SPECS if allow_tools else None,
            json_mode=not allow_tools,
            temperature=0.0,
            max_output_tokens=1800,
        )
        llm_calls += 1
        total_in += resp.usage.input_tokens
        total_out += resp.usage.output_tokens
        total_cached += resp.usage.cached_tokens
        total_thought += resp.usage.thought_tokens
        total_backoff_ms += resp.backoff_ms

        if resp.tool_calls:
            messages.append(
                LLMMessage(role="assistant", text=resp.text, tool_calls=resp.tool_calls)
            )
            results: list[ToolResultMessage] = []
            for tc in resp.tool_calls:
                trace = toolbox.execute(tc.name, tc.arguments)
                results.append(
                    ToolResultMessage(
                        call_id=tc.call_id,
                        name=tc.name,
                        content=trace.result_text,
                    )
                )
            messages.append(LLMMessage(role="tool", tool_results=results))
            continue

        final_text = resp.text
        rec, parse_err = parse_recommendation(final_text)

        # If parse succeeded, run the deterministic citation grounding gate!
        sources = {"SNAPSHOT": snapshot_text, **toolbox.sources_map()}
        grounding_issues: list[str] = []
        if rec is not None:
            if not rec.evidence:
                grounding_issues.append("evidence list is empty; cite decisive ref_ids and values.")
            else:
                g = verify_citations(rec.evidence, sources)
                if g.missing_refs:
                    grounding_issues.append(
                        f"Unknown ref_ids cited: {g.missing_refs}. Valid refs: {sorted(sources)}."
                    )
                if g.ungrounded_values:
                    grounding_issues.append(
                        f"Values not found verbatim in cited ref: {g.ungrounded_values}."
                    )

        if rec is not None and not grounding_issues:
            break

        if repairs < max_repairs and llm_calls < max_llm_calls:
            repairs += 1
            feedback_parts: list[str] = []
            if parse_err:
                feedback_parts.append(f"Schema/JSON error: {parse_err}")
            feedback_parts.extend(grounding_issues)
            messages.append(LLMMessage(role="assistant", text=final_text))
            messages.append(
                LLMMessage(
                    role="user",
                    text=(
                        "Your final recommendation failed deterministic validation. "
                        "Fix these exact issues and return ONLY the corrected JSON object:\n- "
                        + "\n- ".join(feedback_parts)
                    ),
                )
            )
            continue

        break

    latency_ms = (time.perf_counter() - t0) * 1000.0
    active_ms = max(0.0, latency_ms - total_backoff_ms)
    cost = estimate_cost_usd(provider.model, total_in, total_out, total_cached, total_thought)
    metrics = RunMetrics(
        latency_ms=round(latency_ms, 2),
        backoff_ms=round(total_backoff_ms, 2),
        active_latency_ms=round(active_ms, 2),
        input_tokens=total_in,
        output_tokens=total_out,
        cached_tokens=total_cached,
        thought_tokens=total_thought,
        est_cost_usd=cost,
        llm_calls=llm_calls,
        tool_calls=len(toolbox.traces),
        repair_triggered=repairs > 0,
    )
    return final_text, rec, parse_err, toolbox.traces, snapshot_text, metrics
