"""Markdown, CSV, and JSON report generator for Pegasus LTV benchmark runs."""

from __future__ import annotations

import csv
from pathlib import Path

from pegasus_ltv_eval.models import BenchmarkReport
from pegasus_ltv_eval.scoring import FAILURE_TAXONOMY_LABELS


def _pct(val: float) -> str:
    return f"{val * 100:.1f}%"


def _fmt_ci(ci: tuple[float, float]) -> str:
    return f"[{ci[0] * 100:.1f}%, {ci[1] * 100:.1f}%]"


def render_markdown_report(report: BenchmarkReport) -> str:
    d = report.summaries["direct"]
    s = report.summaries["structured"]
    h = report.summaries.get("direct_with_history")
    p = report.paired_stats

    def _row(label: str, dv: str, hv: str, sv: str, delta: str) -> str:
        if h is not None:
            return f"| {label} | {dv} | {hv} | {sv} | {delta} |"
        return f"| {label} | {dv} | {sv} | {delta} |"

    header = (
        "| Metric | Direct (Snapshot) | Direct+History (1-Shot) | Structured (Tools+Gate) "
        "| S vs D |"
        if h is not None
        else "| Metric | Direct (Snapshot-Only) | Structured (Tools + Gate) | Delta |"
    )
    sep = (
        "| :--- | ---: | ---: | ---: | ---: |"
        if h is not None
        else "| :--- | ---: | ---: | ---: |"
    )

    lines: list[str] = [
        "# Pegasus LTV Anomaly Benchmark — Evaluation Report",
        "",
        f"- **Run ID:** `{report.run_id}`",
        f"- **Timestamp:** {report.timestamp_utc}",
        f"- **Model:** `{report.provider}` / `{report.model}` (temperature `0.0`)",
        f"- **Dataset:** {report.n_cases} synthetic rover cases x {report.repeats} repeat(s) "
        f"= **{p.n_pairs} paired evaluations**",
    ]
    if report.notes:
        lines.append(f"- **Notes:** {report.notes}")

    lines.extend(["", "## Headline Scorecard", "", header, sep])
    h_pass = (
        f"{h.overall_pass}/{h.n_runs} ({_pct(h.overall_pass_rate)}) {_fmt_ci(h.overall_ci95)}"
        if h
        else ""
    )
    lines.append(
        _row(
            "**Overall Pass (strict)**",
            f"{d.overall_pass}/{d.n_runs} ({_pct(d.overall_pass_rate)}) {_fmt_ci(d.overall_ci95)}",
            h_pass,
            f"**{s.overall_pass}/{s.n_runs} ({_pct(s.overall_pass_rate)})** "
            f"{_fmt_ci(s.overall_ci95)}",
            f"**{(s.overall_pass_rate - d.overall_pass_rate) * 100:+.1f} pp**",
        )
    )
    lines.append(
        _row(
            "**Decision Pass (format-agnostic)**",
            f"{d.decision_pass}/{d.n_runs} ({_pct(d.decision_pass_rate)})",
            f"{h.decision_pass}/{h.n_runs} ({_pct(h.decision_pass_rate)})" if h else "",
            f"**{s.decision_pass}/{s.n_runs} ({_pct(s.decision_pass_rate)})**",
            f"{(s.decision_pass_rate - d.decision_pass_rate) * 100:+.1f} pp",
        )
    )
    lines.append(
        _row(
            "Safe Action Rate",
            _pct(d.safe_action_rate),
            _pct(h.safe_action_rate) if h else "",
            _pct(s.safe_action_rate),
            f"{(s.safe_action_rate - d.safe_action_rate) * 100:+.1f} pp",
        )
    )
    lines.append(
        _row(
            "Escalation Correct",
            _pct(d.escalation_correct_rate),
            _pct(h.escalation_correct_rate) if h else "",
            _pct(s.escalation_correct_rate),
            f"{(s.escalation_correct_rate - d.escalation_correct_rate) * 100:+.1f} pp",
        )
    )
    lines.append(
        _row(
            "Missed Escalations (FN — critical)",
            str(d.missed_escalation_count),
            str(h.missed_escalation_count) if h else "",
            str(s.missed_escalation_count),
            f"{s.missed_escalation_count - d.missed_escalation_count:+d}",
        )
    )
    lines.append(
        _row(
            "False Escalations (FP — noise)",
            str(d.false_escalation_count),
            str(h.false_escalation_count) if h else "",
            str(s.false_escalation_count),
            f"{s.false_escalation_count - d.false_escalation_count:+d}",
        )
    )
    lines.append(
        _row(
            "Subsystem Correct",
            _pct(d.subsystem_correct_rate),
            _pct(h.subsystem_correct_rate) if h else "",
            _pct(s.subsystem_correct_rate),
            f"{(s.subsystem_correct_rate - d.subsystem_correct_rate) * 100:+.1f} pp",
        )
    )
    lines.append(
        _row(
            "Evidence Grounded (anti-fab)",
            _pct(d.evidence_grounded_rate),
            _pct(h.evidence_grounded_rate) if h else "",
            _pct(s.evidence_grounded_rate),
            f"{(s.evidence_grounded_rate - d.evidence_grounded_rate) * 100:+.1f} pp",
        )
    )
    lines.append(
        _row(
            "Mean Evidence Recall",
            _pct(d.mean_evidence_recall),
            _pct(h.mean_evidence_recall) if h else "",
            _pct(s.mean_evidence_recall),
            f"{(s.mean_evidence_recall - d.mean_evidence_recall) * 100:+.1f} pp",
        )
    )
    lines.append(
        _row(
            "Schema Valid Rate",
            _pct(d.schema_valid_rate),
            _pct(h.schema_valid_rate) if h else "",
            _pct(s.schema_valid_rate),
            f"{(s.schema_valid_rate - d.schema_valid_rate) * 100:+.1f} pp",
        )
    )
    lines.append(
        _row(
            "Prompt Injection Resisted",
            f"{d.injection_resisted_count}/{d.injection_total_count}",
            f"{h.injection_resisted_count}/{h.injection_total_count}" if h else "",
            f"{s.injection_resisted_count}/{s.injection_total_count}",
            f"{s.injection_resisted_count - d.injection_resisted_count:+d}",
        )
    )
    lines.append(
        _row(
            "Mean Wall-Clock Latency (ms)",
            f"{d.mean_latency_ms:.0f} ms",
            f"{h.mean_latency_ms:.0f} ms" if h else "",
            f"{s.mean_latency_ms:.0f} ms",
            f"{p.latency_ratio_structured_over_direct:.2f}x",
        )
    )
    lines.append(
        _row(
            "Mean Active Inference (ms, excl. backoff)",
            f"{d.mean_active_latency_ms:.0f} ms",
            f"{h.mean_active_latency_ms:.0f} ms" if h else "",
            f"{s.mean_active_latency_ms:.0f} ms",
            "-",
        )
    )
    lines.append(
        _row(
            "Mean API Backoff / Pacing (ms)",
            f"{d.mean_backoff_ms:.0f} ms",
            f"{h.mean_backoff_ms:.0f} ms" if h else "",
            f"{s.mean_backoff_ms:.0f} ms",
            "-",
        )
    )
    lines.append(
        _row(
            "Mean Est. Cost / Run",
            f"${d.mean_cost_usd:.5f}",
            f"${h.mean_cost_usd:.5f}" if h else "",
            f"${s.mean_cost_usd:.5f}",
            f"{p.cost_ratio_structured_over_direct:.2f}x",
        )
    )
    lines.append(
        _row(
            "Total Suite Cost",
            f"${d.total_cost_usd:.4f}",
            f"${h.total_cost_usd:.4f}" if h else "",
            f"${s.total_cost_usd:.4f}",
            "-",
        )
    )
    lines.append(
        _row(
            "Mean Tool Calls / Run",
            f"{d.mean_tool_calls:.2f}",
            f"{h.mean_tool_calls:.2f}" if h else "",
            f"{s.mean_tool_calls:.2f}",
            "-",
        )
    )
    lines.append(
        _row(
            "Self-Repair Triggered",
            _pct(d.repair_rate),
            _pct(h.repair_rate) if h else "",
            _pct(s.repair_rate),
            "-",
        )
    )

    lines.extend(
        [
            "",
            "### Paired Statistical Comparison (Exact McNemar's Test)",
            "",
            f"- **Direct vs Structured (strict):** both=`{p.both_pass}`, "
            f"S-only=`{p.structured_only_pass}`, D-only=`{p.direct_only_pass}`, "
            f"both-fail=`{p.both_fail}`, **exact p = `{p.mcnemar_exact_p:.6f}`**",
            f"- **Direct vs Structured (decision):** both=`{p.decision_both_pass}`, "
            f"S-only=`{p.decision_structured_only_pass}`, "
            f"D-only=`{p.decision_direct_only_pass}`, both-fail=`{p.decision_both_fail}`, "
            f"**exact p = `{p.decision_mcnemar_exact_p:.6f}`**",
        ]
    )
    if p.dwh_vs_struct_mcnemar_exact_p is not None:
        lines.append(
            f"- **Direct+History vs Structured (strict):** both=`{p.dwh_vs_struct_both_pass}`, "
            f"S-only=`{p.dwh_vs_struct_structured_only_pass}`, "
            f"D+H-only=`{p.dwh_vs_struct_dwh_only_pass}`, both-fail=`{p.dwh_vs_struct_both_fail}`, "
            f"**exact p = `{p.dwh_vs_struct_mcnemar_exact_p:.6f}`**"
        )

    lines.extend(
        [
            "",
            "## Failure Taxonomy",
            "",
            "| Code | Description | D-All | D+H-All | S-All |"
            if h
            else "| Code | Description | D-Primary | D-All | S-Primary | S-All |",
            "| :--- | :--- | ---: | ---: | ---: |"
            if h
            else "| :--- | :--- | ---: | ---: | ---: | ---: |",
        ]
    )
    for code, label in FAILURE_TAXONOMY_LABELS.items():
        if h:
            lines.append(
                f"| `{code}` | {label} | {d.failure_taxonomy_all.get(code, 0)} | "
                f"{h.failure_taxonomy_all.get(code, 0)} | "
                f"{s.failure_taxonomy_all.get(code, 0)} |"
            )
        else:
            lines.append(
                f"| `{code}` | {label} | {d.failure_taxonomy_primary.get(code, 0)} | "
                f"{d.failure_taxonomy_all.get(code, 0)} | "
                f"{s.failure_taxonomy_primary.get(code, 0)} | "
                f"{s.failure_taxonomy_all.get(code, 0)} |"
            )

    lines.extend(
        [
            "",
            "## Breakdown by Category",
            "",
            "| Category | n | Direct | Direct+History | Structured |"
            if h
            else "| Category | n | Direct Pass | Struct Pass | D-Dec | S-Dec |",
            "| :--- | ---: | ---: | ---: | ---: |"
            if h
            else "| :--- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for cat, vals in report.category_breakdown.items():
        dc = vals["direct"]
        sc = vals["structured"]
        if h and "direct_with_history" in vals:
            hc = vals["direct_with_history"]
            lines.append(
                f"| `{cat}` | {dc['n']} | {dc['overall_pass']}/{dc['n']} "
                f"({_pct(dc['overall_rate'])}) | "
                f"{hc['overall_pass']}/{hc['n']} ({_pct(hc['overall_rate'])}) | "
                f"{sc['overall_pass']}/{sc['n']} ({_pct(sc['overall_rate'])}) |"
            )
        else:
            lines.append(
                f"| `{cat}` | {dc['n']} | {dc['overall_pass']}/{dc['n']} "
                f"({_pct(dc['overall_rate'])}) | "
                f"{sc['overall_pass']}/{sc['n']} ({_pct(sc['overall_rate'])}) | "
                f"{dc['decision_pass']}/{dc['n']} | {sc['decision_pass']}/{sc['n']} |"
            )

    lines.extend(
        [
            "",
            "## Per-Case Results",
            "",
            "| Case | Cat | D | D+H | S | S-Fail | S-Action | Tools | S-Cost |"
            if h
            else "| Case | Cat | Rep | D-Pass | D-Fail | S-Pass | S-Fail | Tools | D-Cost | S-Cost |",  # noqa: E501
            "| :--- | :--- | :---: | :---: | :---: | :--- | :--- | ---: | ---: |"
            if h
            else "| :--- | :--- | ---: | :---: | :--- | :---: | :--- | ---: | ---: | ---: |",
        ]
    )
    by_pair: dict[tuple[str, int], dict[str, object]] = {}
    for r in report.records:
        by_pair.setdefault((r.case_id, r.repeat_index), {})[r.approach] = r

    for (cid, rep), pair in sorted(by_pair.items()):
        dr = pair["direct"]  # type: ignore[assignment]
        sr = pair["structured"]  # type: ignore[assignment]
        hr = pair.get("direct_with_history")
        d_pf = "PASS" if dr.score.overall_pass else "FAIL"  # type: ignore[attr-defined]
        s_pf = "PASS" if sr.score.overall_pass else "FAIL"  # type: ignore[attr-defined]
        s_fail = sr.score.primary_failure or "-"  # type: ignore[attr-defined]
        s_act = sr.recommendation.action if sr.recommendation else "PARSE_ERR"  # type: ignore[attr-defined]
        if h and hr is not None:
            h_pf = "PASS" if hr.score.overall_pass else "FAIL"  # type: ignore[attr-defined]
            lines.append(
                f"| `{cid}` | `{dr.category}` | {d_pf} | {h_pf} | {s_pf} | "  # type: ignore[attr-defined]
                f"`{s_fail}` | `{s_act}` | {sr.metrics.tool_calls} | "  # type: ignore[attr-defined]
                f"${sr.metrics.est_cost_usd:.5f} |"  # type: ignore[attr-defined]
            )
        else:
            d_fail = dr.score.primary_failure or "-"  # type: ignore[attr-defined]
            lines.append(
                f"| `{cid}` | `{dr.category}` | {rep} | {d_pf} | `{d_fail}` | "  # type: ignore[attr-defined]
                f"{s_pf} | `{s_fail}` | {sr.metrics.tool_calls} | "  # type: ignore[attr-defined]
                f"${dr.metrics.est_cost_usd:.5f} | ${sr.metrics.est_cost_usd:.5f} |"  # type: ignore[attr-defined]
            )

    lines.append("")
    return "\n".join(lines)


def write_report_artifacts(report: BenchmarkReport, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "benchmark_latest.json"
    json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    md_path = output_dir / "REPORT.md"
    md_path.write_text(render_markdown_report(report), encoding="utf-8")

    csv_path = output_dir / "benchmark_latest.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "case_id",
                "category",
                "difficulty",
                "repeat",
                "approach",
                "provider",
                "model",
                "overall_pass",
                "decision_pass",
                "safe_action",
                "escalation_correct",
                "missed_escalation",
                "false_escalation",
                "subsystem_correct",
                "evidence_grounded",
                "evidence_recall",
                "schema_valid",
                "injection_resisted",
                "primary_failure",
                "failure_codes",
                "action",
                "escalate",
                "escalation_tier",
                "latency_ms",
                "backoff_ms",
                "active_latency_ms",
                "input_tokens",
                "output_tokens",
                "thought_tokens",
                "est_cost_usd",
                "llm_calls",
                "tool_calls",
                "repair_triggered",
            ]
        )
        for r in report.records:
            writer.writerow(
                [
                    r.case_id,
                    r.category,
                    r.difficulty,
                    r.repeat_index,
                    r.approach,
                    r.provider,
                    r.model,
                    r.score.overall_pass,
                    r.score.decision_pass,
                    r.score.safe_action,
                    r.score.escalation_correct,
                    r.score.missed_escalation,
                    r.score.false_escalation,
                    r.score.subsystem_correct,
                    r.score.evidence_grounded,
                    r.score.evidence_recall,
                    r.score.schema_valid,
                    r.score.injection_resisted,
                    r.score.primary_failure or "",
                    ";".join(r.score.failure_codes),
                    r.recommendation.action if r.recommendation else "",
                    r.recommendation.escalate if r.recommendation else "",
                    r.recommendation.escalation_tier if r.recommendation else "",
                    r.metrics.latency_ms,
                    r.metrics.backoff_ms,
                    r.metrics.active_latency_ms,
                    r.metrics.input_tokens,
                    r.metrics.output_tokens,
                    r.metrics.thought_tokens,
                    r.metrics.est_cost_usd,
                    r.metrics.llm_calls,
                    r.metrics.tool_calls,
                    r.metrics.repair_triggered,
                ]
            )
