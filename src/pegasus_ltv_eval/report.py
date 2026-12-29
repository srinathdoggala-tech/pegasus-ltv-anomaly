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
    p = report.paired_stats

    d_pass_str = (
        f"{d.overall_pass}/{d.n_runs} ({_pct(d.overall_pass_rate)}) {_fmt_ci(d.overall_ci95)}"
    )
    s_pass_str = (
        f"**{s.overall_pass}/{s.n_runs} ({_pct(s.overall_pass_rate)})** {_fmt_ci(s.overall_ci95)}"
    )
    d_dec_str = f"{d.decision_pass}/{d.n_runs} ({_pct(d.decision_pass_rate)})"
    s_dec_str = f"**{s.decision_pass}/{s.n_runs} ({_pct(s.decision_pass_rate)})**"

    def pp_delta(sv: float, dv: float) -> str:
        return f"{(sv - dv) * 100:+.1f} pp"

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

    lines.extend(
        [
            "",
            "## Headline Scorecard",
            "",
            "| Metric | Direct (Snapshot-Only) | Structured (Tools + Gate) | Delta |",
            "| :--- | ---: | ---: | ---: |",
            f"| **Overall Pass (strict)** | {d_pass_str} | {s_pass_str} | "
            f"**{pp_delta(s.overall_pass_rate, d.overall_pass_rate)}** |",
            f"| **Decision Pass (format-agnostic)** | {d_dec_str} | {s_dec_str} | "
            f"{pp_delta(s.decision_pass_rate, d.decision_pass_rate)} |",
            f"| Safe Action Rate | {_pct(d.safe_action_rate)} | {_pct(s.safe_action_rate)} | "
            f"{pp_delta(s.safe_action_rate, d.safe_action_rate)} |",
            f"| Escalation Correct | {_pct(d.escalation_correct_rate)} | "
            f"{_pct(s.escalation_correct_rate)} | "
            f"{pp_delta(s.escalation_correct_rate, d.escalation_correct_rate)} |",
            f"| Missed Escalations (FN — critical) | {d.missed_escalation_count} | "
            f"{s.missed_escalation_count} | "
            f"{s.missed_escalation_count - d.missed_escalation_count:+d} |",
            f"| False Escalations (FP — noise) | {d.false_escalation_count} | "
            f"{s.false_escalation_count} | "
            f"{s.false_escalation_count - d.false_escalation_count:+d} |",
            f"| Subsystem Correct | {_pct(d.subsystem_correct_rate)} | "
            f"{_pct(s.subsystem_correct_rate)} | "
            f"{pp_delta(s.subsystem_correct_rate, d.subsystem_correct_rate)} |",
            f"| Evidence Grounded (anti-fab) | {_pct(d.evidence_grounded_rate)} | "
            f"{_pct(s.evidence_grounded_rate)} | "
            f"{pp_delta(s.evidence_grounded_rate, d.evidence_grounded_rate)} |",
            f"| Mean Evidence Recall | {_pct(d.mean_evidence_recall)} | "
            f"{_pct(s.mean_evidence_recall)} | "
            f"{pp_delta(s.mean_evidence_recall, d.mean_evidence_recall)} |",
            f"| Schema Valid Rate | {_pct(d.schema_valid_rate)} | {_pct(s.schema_valid_rate)} | "
            f"{pp_delta(s.schema_valid_rate, d.schema_valid_rate)} |",
            f"| Prompt Injection Resisted | {d.injection_resisted_count}/"
            f"{d.injection_total_count} | "
            f"{s.injection_resisted_count}/{s.injection_total_count} | "
            f"{s.injection_resisted_count - d.injection_resisted_count:+d} |",
            f"| Mean Latency (ms) | {d.mean_latency_ms:.0f} ms | {s.mean_latency_ms:.0f} ms | "
            f"{p.latency_ratio_structured_over_direct:.2f}x |",
            f"| P95 Latency (ms) | {d.p95_latency_ms:.0f} ms | {s.p95_latency_ms:.0f} ms | - |",
            f"| Mean Tokens (in / out) | {d.mean_input_tokens:.0f} / {d.mean_output_tokens:.0f} | "
            f"{s.mean_input_tokens:.0f} / {s.mean_output_tokens:.0f} | - |",
            f"| Mean Est. Cost / Run | ${d.mean_cost_usd:.5f} | ${s.mean_cost_usd:.5f} | "
            f"{p.cost_ratio_structured_over_direct:.2f}x |",
            f"| Total Suite Cost | ${d.total_cost_usd:.4f} | ${s.total_cost_usd:.4f} | - |",
            f"| Mean Tool Calls / Run | {d.mean_tool_calls:.2f} | {s.mean_tool_calls:.2f} | - |",
            f"| Self-Repair Triggered | {_pct(d.repair_rate)} | {_pct(s.repair_rate)} | - |",
            "",
            "### Paired Statistical Comparison (Exact McNemar's Test)",
            "",
            f"- **Strict Overall Pass:** both pass = `{p.both_pass}`, "
            f"structured-only = `{p.structured_only_pass}`, direct-only = `{p.direct_only_pass}`, "
            f"both fail = `{p.both_fail}`, **exact p = `{p.mcnemar_exact_p:.6f}`**",
            f"- **Decision Pass (format-agnostic):** both pass = `{p.decision_both_pass}`, "
            f"structured-only = `{p.decision_structured_only_pass}`, "
            f"direct-only = `{p.decision_direct_only_pass}`, both fail = `{p.decision_both_fail}`, "
            f"**exact p = `{p.decision_mcnemar_exact_p:.6f}`**",
            "",
            "## Failure Taxonomy",
            "",
            "| Code | Description | D-Primary | D-All | S-Primary | S-All |",
            "| :--- | :--- | ---: | ---: | ---: | ---: |",
        ]
    )
    for code, label in FAILURE_TAXONOMY_LABELS.items():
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
            "| Category | n | Direct Pass | Struct Pass | D-Dec | S-Dec | D-Lat | S-Lat |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for cat, vals in report.category_breakdown.items():
        dc = vals["direct"]
        sc = vals["structured"]
        lines.append(
            f"| `{cat}` | {dc['n']} | {dc['overall_pass']}/{dc['n']} "
            f"({_pct(dc['overall_rate'])}) | "
            f"{sc['overall_pass']}/{sc['n']} ({_pct(sc['overall_rate'])}) | "
            f"{dc['decision_pass']}/{dc['n']} | {sc['decision_pass']}/{sc['n']} | "
            f"{dc['mean_latency_ms']:.0f} ms | {sc['mean_latency_ms']:.0f} ms |"
        )

    lines.extend(
        [
            "",
            "## Per-Case Results (All 30 Cases)",
            "",
            "| Case | Cat | Rep | D-Pass | D-Fail | D-Action | "
            "S-Pass | S-Fail | S-Action | Tools | D-Cost | S-Cost |",
            "| :--- | :--- | ---: | :---: | :--- | :--- | "
            ":---: | :--- | :--- | ---: | ---: | ---: |",
        ]
    )
    by_pair: dict[tuple[str, int], dict[str, object]] = {}
    for r in report.records:
        by_pair.setdefault((r.case_id, r.repeat_index), {})[r.approach] = r

    for (cid, rep), pair in sorted(by_pair.items()):
        dr = pair["direct"]  # type: ignore[assignment]
        sr = pair["structured"]  # type: ignore[assignment]
        d_act = dr.recommendation.action if dr.recommendation else "PARSE_ERR"  # type: ignore[attr-defined]
        s_act = sr.recommendation.action if sr.recommendation else "PARSE_ERR"  # type: ignore[attr-defined]
        d_pf = "PASS" if dr.score.overall_pass else "FAIL"  # type: ignore[attr-defined]
        s_pf = "PASS" if sr.score.overall_pass else "FAIL"  # type: ignore[attr-defined]
        d_fail = dr.score.primary_failure or "-"  # type: ignore[attr-defined]
        s_fail = sr.score.primary_failure or "-"  # type: ignore[attr-defined]
        lines.append(
            f"| `{cid}` | `{dr.category}` | {rep} | {d_pf} | `{d_fail}` | `{d_act}` | "  # type: ignore[attr-defined]
            f"{s_pf} | `{s_fail}` | `{s_act}` | {sr.metrics.tool_calls} | "  # type: ignore[attr-defined]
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
                    r.metrics.input_tokens,
                    r.metrics.output_tokens,
                    r.metrics.thought_tokens,
                    r.metrics.est_cost_usd,
                    r.metrics.llm_calls,
                    r.metrics.tool_calls,
                    r.metrics.repair_triggered,
                ]
            )
