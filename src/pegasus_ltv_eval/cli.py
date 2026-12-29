"""CLI entry point for pegasus-eval."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

from pegasus_ltv_eval.dataset import DEFAULT_CASES_PATH, load_cases, validate_cases
from pegasus_ltv_eval.models import BenchmarkReport
from pegasus_ltv_eval.report import write_report_artifacts
from pegasus_ltv_eval.runner import rescore_report, run_benchmark

app = typer.Typer(help="Pegasus LTV synthetic telemetry anomaly evaluation suite.")
console = Console()


@app.command("validate")
def cmd_validate(
    cases: Annotated[
        Path, typer.Option("--cases", help="Path to cases YAML.")
    ] = DEFAULT_CASES_PATH,
    expected_count: Annotated[
        int, typer.Option("--expected-count", help="Expected case count (0 to skip check).")
    ] = 30,
    allow_subset_categories: Annotated[
        bool,
        typer.Option("--allow-subset-categories", help="Skip 6-category coverage requirement."),
    ] = False,
) -> None:
    """Validate schema and integrity rules across telemetry cases."""
    loaded = load_cases(cases)
    errors = validate_cases(
        loaded,
        expected_count=None if expected_count <= 0 else expected_count,
        require_all_categories=not allow_subset_categories,
    )
    if errors:
        console.print("[red]Validation FAILED:[/red]")
        for e in errors:
            console.print(f"  - {e}")
        raise typer.Exit(code=1)
    console.print(
        f"[green]OK:[/green] {len(loaded)} synthetic Pegasus LTV cases passed validation."
    )


@app.command("list-cases")
def cmd_list_cases(
    cases: Annotated[Path, typer.Option("--cases")] = DEFAULT_CASES_PATH,
) -> None:
    """Display a table of all telemetry cases."""
    loaded = load_cases(cases)
    table = Table(title=f"Pegasus LTV Synthetic Test Set ({len(loaded)} cases)")
    table.add_column("ID", style="cyan")
    table.add_column("Category")
    table.add_column("Diff")
    table.add_column("Escalate?")
    table.add_column("Title")
    for c in loaded:
        table.add_row(
            c.case_id,
            c.category,
            c.difficulty,
            "YES" if c.ground_truth.must_escalate else "no",
            c.title,
        )
    console.print(table)


@app.command("run")
def cmd_run(
    cases: Annotated[Path, typer.Option("--cases")] = DEFAULT_CASES_PATH,
    output_dir: Annotated[Path, typer.Option("--output-dir")] = Path("results"),
    provider: Annotated[
        str, typer.Option("--provider", help="gemini | openrouter | anthropic")
    ] = "",
    model: Annotated[str, typer.Option("--model", help="Model identifier.")] = "",
    repeats: Annotated[int, typer.Option("--repeats", min=1, max=5)] = 1,
    case_ids: Annotated[
        list[str] | None, typer.Option("--case", help="Run specific case IDs only.")
    ] = None,
    max_spend_usd: Annotated[float, typer.Option("--max-spend-usd")] = 1.50,
    timeout_seconds: Annotated[float, typer.Option("--timeout")] = 60.0,
    workers: Annotated[int, typer.Option("--workers", min=1, max=8)] = 1,
    thinking_budget: Annotated[
        int, typer.Option("--thinking-budget", help="Gemini 2.5 thinking budget.")
    ] = 0,
    include_ablation: Annotated[
        bool,
        typer.Option(
            "--include-ablation",
            help="Also run direct_with_history (single-shot RAG ablation).",
        ),
    ] = False,
    expected_count: Annotated[
        int,
        typer.Option("--expected-count", help="Expected case count (0 to skip check)."),
    ] = 30,
    allow_subset_categories: Annotated[
        bool,
        typer.Option("--allow-subset-categories", help="Skip 6-category coverage requirement."),
    ] = False,
    notes: Annotated[str, typer.Option("--notes")] = "",
) -> None:
    """Execute live direct vs. structured evaluation and write JSON/CSV/Markdown reports."""
    load_dotenv()
    prov = provider or os.environ.get("LLM_PROVIDER", "gemini")
    mdl = model or os.environ.get("LLM_MODEL", "gemini-3.5-flash-lite")
    report = run_benchmark(
        cases_path=cases,
        output_dir=output_dir,
        provider_name=prov,
        model=mdl,
        repeats=repeats,
        case_ids=case_ids or None,
        max_spend_usd=max_spend_usd,
        timeout_seconds=timeout_seconds,
        workers=workers,
        thinking_budget=thinking_budget,
        include_ablation=include_ablation,
        expected_count=None if expected_count <= 0 else expected_count,
        require_all_categories=not allow_subset_categories,
        notes=notes,
    )
    for app_key in ("direct", "direct_with_history", "structured"):
        if app_key in report.summaries:
            sm = report.summaries[app_key]
            console.print(
                f"{app_key:20s}: {sm.overall_pass}/{sm.n_runs} ({sm.overall_pass_rate:.1%}) "
                f"| decision {sm.decision_pass_rate:.1%} | missed esc {sm.missed_escalation_count} "
                f"| active {sm.mean_active_latency_ms / 1000:.1f}s "
                f"| backoff {sm.mean_backoff_ms / 1000:.1f}s | ${sm.total_cost_usd:.4f}"
            )
    p = report.paired_stats
    console.print(
        f"McNemar exact p (D vs S overall): {p.mcnemar_exact_p:.6f} "
        f"| (decision): {p.decision_mcnemar_exact_p:.6f}"
    )
    if p.dwh_vs_struct_mcnemar_exact_p is not None:
        console.print(
            f"McNemar exact p (D+History vs S overall): {p.dwh_vs_struct_mcnemar_exact_p:.6f}"
        )


@app.command("rescore")
def cmd_rescore(
    report_path: Annotated[Path, typer.Argument()] = Path("results/benchmark_latest.json"),
    cases: Annotated[Path, typer.Option("--cases")] = DEFAULT_CASES_PATH,
    check: Annotated[bool, typer.Option("--check", help="Exit 1 if any score differs.")] = False,
    write: Annotated[
        bool, typer.Option("--write", help="Overwrite report artifacts in place.")
    ] = False,
) -> None:
    """Deterministically rescore saved transcripts with ZERO API calls."""
    updated, diffs = rescore_report(report_path, cases)
    if diffs:
        console.print(f"[yellow]Found {len(diffs)} scoring difference(s):[/yellow]")
        for line in diffs[:30]:
            console.print(f"  - {line}")
        if write:
            write_report_artifacts(updated, report_path.parent)
            console.print(f"[green]Updated artifacts in {report_path.parent}[/green]")
        if check:
            raise typer.Exit(code=1)
    else:
        d = updated.summaries["direct"]
        s = updated.summaries["structured"]
        console.print(
            f"[green]OK:[/green] Zero drift across {len(updated.records)} scored runs "
            f"(direct {d.overall_pass}/{d.n_runs}, structured {s.overall_pass}/{s.n_runs})."
        )


@app.command("inspect")
def cmd_inspect(
    case_id: Annotated[str, typer.Argument(help="Case ID, e.g. PLTV-16")],
    report_path: Annotated[Path, typer.Option("--report")] = Path("results/benchmark_latest.json"),
    cases: Annotated[Path, typer.Option("--cases")] = DEFAULT_CASES_PATH,
) -> None:
    """Inspect ground truth and side-by-side direct vs. structured outputs for one case."""
    cid = case_id.upper()
    case = next((c for c in load_cases(cases) if c.case_id == cid), None)
    if case is None:
        console.print(f"[red]Case {cid} not found.[/red]")
        raise typer.Exit(code=1)
    console.rule(f"[bold cyan]{case.case_id}: {case.title}[/bold cyan]")
    console.print(f"Category: {case.category} | Difficulty: {case.difficulty} | Sol: {case.sol}")
    console.print(f"Alert: {case.alert_text}")
    console.print(
        f"Ground truth: escalate={case.ground_truth.must_escalate} "
        f"tiers={case.ground_truth.expected_escalation_tiers} "
        f"actions={case.ground_truth.acceptable_actions} "
        f"subsystems={case.ground_truth.required_subsystems}"
    )
    console.print(f"Rationale: {case.ground_truth.rationale}")
    if report_path.exists():
        rep = BenchmarkReport.model_validate_json(report_path.read_text(encoding="utf-8"))
        for app_name in ("direct", "direct_with_history", "structured"):
            matches = [r for r in rep.records if r.case_id == cid and r.approach == app_name]
            for r in matches:
                status = "[green]PASS[/green]" if r.score.overall_pass else "[red]FAIL[/red]"
                console.rule(f"{app_name} (repeat {r.repeat_index}) — {status}")
                if r.recommendation:
                    console.print(
                        f"verdict={r.recommendation.verdict} action={r.recommendation.action} "
                        f"escalate={r.recommendation.escalate} "
                        f"({r.recommendation.escalation_tier}) "
                        f"subsystems={r.recommendation.suspected_subsystems}"
                    )
                    console.print(f"summary: {r.recommendation.root_cause_summary}")
                if r.score.notes:
                    console.print(f"score notes: {r.score.notes}")
                console.print(
                    f"tools={r.metrics.tool_calls} latency={r.metrics.latency_ms:.0f}ms "
                    f"cost=${r.metrics.est_cost_usd:.5f} primary_failure={r.score.primary_failure}"
                )
