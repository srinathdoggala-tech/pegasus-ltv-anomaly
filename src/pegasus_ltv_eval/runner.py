"""Evaluation runner, transcript persistence, and zero-key deterministic rescoring."""

from __future__ import annotations

import concurrent.futures
import json
from datetime import UTC, datetime
from pathlib import Path

from pegasus_ltv_eval.agents.direct import run_direct_agent, run_direct_with_history_agent
from pegasus_ltv_eval.agents.structured import run_structured_agent
from pegasus_ltv_eval.dataset import load_cases, validate_cases
from pegasus_ltv_eval.models import (
    BenchmarkReport,
    CaseRunRecord,
    RunMetrics,
    TelemetryCase,
)
from pegasus_ltv_eval.pricing import SpendCapExceededError, SpendGuard
from pegasus_ltv_eval.providers import build_provider
from pegasus_ltv_eval.report import write_report_artifacts
from pegasus_ltv_eval.scoring import (
    compute_category_breakdown,
    compute_paired_stats,
    score_run,
    summarize_approach,
)
from pegasus_ltv_eval.tools import format_snapshot_text


def _run_one(
    case: TelemetryCase,
    approach: str,
    repeat_index: int,
    provider_name: str,
    model: str,
    timeout_seconds: float,
    spend_guard: SpendGuard,
    thinking_budget: int | None,
) -> CaseRunRecord:
    provider = build_provider(
        provider_name,
        model,
        timeout_seconds=timeout_seconds,
        spend_guard=spend_guard,
        thinking_budget=thinking_budget,
    )
    snapshot_text = format_snapshot_text(case)
    tool_traces = []
    rec = None
    parse_err = None
    exec_err = None
    raw_text = ""
    metrics = RunMetrics(
        latency_ms=0.0,
        input_tokens=0,
        output_tokens=0,
        est_cost_usd=0.0,
        llm_calls=0,
        tool_calls=0,
    )
    import time as _time

    t0 = _time.perf_counter()
    try:
        if approach == "direct":
            raw_text, rec, parse_err, snapshot_text, metrics = run_direct_agent(case, provider)
        elif approach == "direct_with_history":
            raw_text, rec, parse_err, tool_traces, snapshot_text, metrics = (
                run_direct_with_history_agent(case, provider)
            )
        elif approach == "structured":
            raw_text, rec, parse_err, tool_traces, snapshot_text, metrics = run_structured_agent(
                case, provider
            )
        else:
            raise ValueError(f"Unknown approach: {approach}")
    except SpendCapExceededError:
        raise
    except Exception as exc:
        exec_err = f"{type(exc).__name__}: {exc}"
        metrics = metrics.model_copy(
            update={"latency_ms": round((_time.perf_counter() - t0) * 1000.0, 2)}
        )

    score = score_run(
        case,
        rec=rec,
        parse_error=parse_err,
        execution_error=exec_err,
        snapshot_text=snapshot_text,
        tool_traces=tool_traces,
    )
    return CaseRunRecord(
        case_id=case.case_id,
        category=case.category,
        difficulty=case.difficulty,
        approach=approach,  # type: ignore[arg-type]
        repeat_index=repeat_index,
        provider=provider_name,
        model=model,
        raw_final_text=raw_text,
        recommendation=rec,
        parse_error=parse_err,
        execution_error=exec_err,
        tool_traces=tool_traces,
        snapshot_text=snapshot_text,
        metrics=metrics,
        score=score,
    )


def run_benchmark(
    *,
    cases_path: Path,
    output_dir: Path,
    provider_name: str = "gemini",
    model: str = "gemini-3.5-flash-lite",
    repeats: int = 1,
    case_ids: list[str] | None = None,
    max_spend_usd: float = 1.50,
    timeout_seconds: float = 60.0,
    workers: int = 3,
    thinking_budget: int | None = 0,
    include_ablation: bool = False,
    expected_count: int | None = 30,
    require_all_categories: bool = True,
    notes: str = "",
) -> BenchmarkReport:
    cases = load_cases(cases_path)
    errors = validate_cases(
        cases,
        expected_count=expected_count,
        require_all_categories=require_all_categories,
    )
    if errors:
        raise ValueError("Dataset validation failed:\n- " + "\n- ".join(errors))

    if case_ids:
        wanted = {cid.strip().upper() for cid in case_ids}
        cases = [c for c in cases if c.case_id.upper() in wanted]
        if not cases:
            raise ValueError(f"No cases matched --cases {case_ids}")

    spend_guard = SpendGuard(max_spend_usd=max_spend_usd)
    approaches = (
        ("direct", "direct_with_history", "structured")
        if include_ablation
        else ("direct", "structured")
    )
    tasks: list[tuple[TelemetryCase, str, int]] = []
    for rep in range(1, repeats + 1):
        for case in cases:
            for app_name in approaches:
                tasks.append((case, app_name, rep))

    records: list[CaseRunRecord] = []
    total = len(tasks)
    if workers <= 1:
        for idx, (case, approach, rep) in enumerate(tasks, start=1):
            rec = _run_one(
                case,
                approach,
                rep,
                provider_name,
                model,
                timeout_seconds,
                spend_guard,
                thinking_budget,
            )
            records.append(rec)
            status = "PASS" if rec.score.overall_pass else f"FAIL({rec.score.primary_failure})"
            print(
                f"[{idx:02d}/{total:02d}] {rec.case_id} {rec.approach:10s} r{rep} -> {status} "
                f"| tools={rec.metrics.tool_calls} {rec.metrics.latency_ms / 1000:.1f}s "
                f"${rec.metrics.est_cost_usd:.5f}",
                flush=True,
            )
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [
                pool.submit(
                    _run_one,
                    case,
                    approach,
                    rep,
                    provider_name,
                    model,
                    timeout_seconds,
                    spend_guard,
                    thinking_budget,
                )
                for case, approach, rep in tasks
            ]
            for idx, fut in enumerate(concurrent.futures.as_completed(futs), start=1):
                rec = fut.result()
                records.append(rec)
                status = "PASS" if rec.score.overall_pass else f"FAIL({rec.score.primary_failure})"
                print(
                    f"[{idx:02d}/{total:02d}] {rec.case_id} {rec.approach:10s} -> {status} "
                    f"| tools={rec.metrics.tool_calls} {rec.metrics.latency_ms / 1000:.1f}s "
                    f"${rec.metrics.est_cost_usd:.5f}",
                    flush=True,
                )

    # Sort deterministically by repeat, case_id, approach
    records.sort(key=lambda r: (r.repeat_index, r.case_id, r.approach))

    now = datetime.now(UTC)
    run_id = f"{provider_name}-{model.replace('/', '_')}-{now.strftime('%Y%m%dT%H%M%SZ')}"
    report = BenchmarkReport(
        run_id=run_id,
        timestamp_utc=now.strftime("%Y-%m-%d %H:%M:%S UTC"),
        provider=provider_name,
        model=model,
        n_cases=len(cases),
        repeats=repeats,
        notes=notes,
        summaries={app_name: summarize_approach(app_name, records) for app_name in approaches},
        category_breakdown=compute_category_breakdown(records),
        paired_stats=compute_paired_stats(records),
        records=records,
    )

    write_report_artifacts(report, output_dir)
    # Persist JSONL transcripts for auditability
    tx_dir = output_dir / "transcripts"
    tx_dir.mkdir(parents=True, exist_ok=True)
    for app in approaches:
        out_path = tx_dir / f"{app}.jsonl"
        lines = [
            json.dumps(r.model_dump(), ensure_ascii=False) for r in records if r.approach == app
        ]
        out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return report


def rescore_report(report_path: Path, cases_path: Path) -> tuple[BenchmarkReport, list[str]]:
    """Deterministically rescore saved run outputs with zero API calls."""
    existing = BenchmarkReport.model_validate_json(report_path.read_text(encoding="utf-8"))
    case_map = {c.case_id: c for c in load_cases(cases_path)}

    rescored_records: list[CaseRunRecord] = []
    diffs: list[str] = []
    for rec in existing.records:
        case = case_map[rec.case_id]
        new_score = score_run(
            case,
            rec=rec.recommendation,
            parse_error=rec.parse_error,
            execution_error=rec.execution_error,
            snapshot_text=rec.snapshot_text or format_snapshot_text(case),
            tool_traces=rec.tool_traces,
        )
        if (
            new_score.overall_pass != rec.score.overall_pass
            or new_score.decision_pass != rec.score.decision_pass
            or new_score.primary_failure != rec.score.primary_failure
            or new_score.evidence_grounded != rec.score.evidence_grounded
        ):
            diffs.append(
                f"{rec.case_id} ({rec.approach} r{rec.repeat_index}): "
                f"pass {rec.score.overall_pass}->{new_score.overall_pass}, "
                f"decision {rec.score.decision_pass}->{new_score.decision_pass}, "
                f"primary {rec.score.primary_failure}->{new_score.primary_failure}"
            )
        rescored_records.append(rec.model_copy(update={"score": new_score}))

    present_approaches = [
        a
        for a in ("direct", "direct_with_history", "structured")
        if any(r.approach == a for r in rescored_records)
    ]
    updated = BenchmarkReport(
        run_id=existing.run_id,
        timestamp_utc=existing.timestamp_utc,
        provider=existing.provider,
        model=existing.model,
        n_cases=existing.n_cases,
        repeats=existing.repeats,
        notes=existing.notes,
        summaries={a: summarize_approach(a, rescored_records) for a in present_approaches},
        category_breakdown=compute_category_breakdown(rescored_records),
        paired_stats=compute_paired_stats(rescored_records),
        records=rescored_records,
    )
    return updated, diffs
