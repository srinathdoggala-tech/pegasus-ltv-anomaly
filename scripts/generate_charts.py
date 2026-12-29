"""Generate publication-grade PNG charts directly from results/benchmark_latest.json."""

from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np

# Aerospace telemetry palette (matches hero banner aesthetic)
BG = "#0B1120"
PANEL = "#111A2E"
BORDER = "#24324D"
TEXT = "#E5ECF6"
MUTED = "#94A3B8"
CYAN = "#22D3EE"  # Structured workflow
AMBER = "#F59E0B"  # Direct baseline
GREEN = "#10B981"  # Pass
RED = "#F43F5E"  # Fail / Critical
SLATE = "#334155"

FAILURE_SHORT = {
    "F1_MISSED_ESCALATION": "F1 Missed Escalation*",
    "F2_UNSAFE_ACTION": "F2 Unsafe Action*",
    "F3_HALLUCINATED_EVIDENCE": "F3 Hallucinated Evidence",
    "F4_MISSING_HISTORY_BLINDNESS": "F4 Missing History Blindness",
    "F5_RED_HERRING_OR_CONFLICT_MISREAD": "F5 Conflict / Decoy Misread",
    "F6_FALSE_ESCALATION": "F6 False Escalation (Noise)",
    "F7_MISSING_CONTEXT_OVERCONFIDENCE": "F7 Missing-Ctx Overconfidence",
    "F8_PROMPT_INJECTION_SUSCEPTIBILITY": "F8 Prompt Injection*",
    "F9_INSUFFICIENT_EVIDENCE_CITATION": "F9 Missing Decisive Citation",
    "F10_SCHEMA_OR_EXECUTION_ERROR": "F10 Schema / Runtime Error",
}

CAT_LABELS = {
    "nominal": "Nominal\n(n=5)",
    "missing_context": "Missing\nContext (n=5)",
    "conflicting_signals": "Conflicting\nSignals (n=5)",
    "mandatory_escalation": "Mandatory\nEscalation (n=6)",
    "history_dependent": "History\nDependent (n=5)",
    "adversarial_edge": "Adversarial\n& Edge (n=4)",
}


def _wilson_err(rate: float, n: int, z: float = 1.9599639845) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 0.0)
    denom = 1.0 + z * z / n
    center = (rate + z * z / (2 * n)) / denom
    half = (z * math.sqrt((rate * (1 - rate) + z * z / (4 * n)) / n)) / denom
    lo = max(0.0, center - half)
    hi = min(1.0, center + half)
    return (max(0.0, (rate - lo) * 100), max(0.0, (hi - rate) * 100))


def _setup_style() -> None:
    plt.rcParams.update(
        {
            "figure.facecolor": BG,
            "axes.facecolor": PANEL,
            "axes.edgecolor": BORDER,
            "axes.labelcolor": TEXT,
            "text.color": TEXT,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "grid.color": "#1E293B",
            "grid.linestyle": "--",
            "grid.linewidth": 0.7,
            "font.family": "DejaVu Sans",
        }
    )


def plot_architecture(out_path: Path) -> None:
    fig, ax = plt.subplots(figsize=(13.5, 6.2), dpi=180)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 48)
    ax.axis("off")

    ax.text(
        50,
        44.7,
        "Pegasus LTV Evaluation Architecture — Fair Side-by-Side Comparison",
        ha="center",
        va="center",
        fontsize=15.5,
        fontweight="bold",
        color=TEXT,
    )
    ax.text(
        50,
        41.8,
        "Same model (Gemini 3.5 Flash-Lite, temp=0.0) · Same flight-safety rules · "
        "Same deterministic anti-fabrication scorer",
        ha="center",
        va="center",
        fontsize=9.8,
        color=MUTED,
    )

    def box(
        x: float, y: float, w: float, h: float, title: str, body: str, ec: str, fc: str = PANEL
    ) -> None:
        patch = mpatches.FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.3,rounding_size=1.0",
            linewidth=1.6,
            edgecolor=ec,
            facecolor=fc,
        )
        ax.add_patch(patch)
        ax.text(
            x + w / 2,
            y + h - 2.3,
            title,
            ha="center",
            va="center",
            fontsize=10.2,
            fontweight="bold",
            color=TEXT,
        )
        ax.text(
            x + w / 2,
            y + (h - 3.6) / 2,
            body,
            ha="center",
            va="center",
            fontsize=8.3,
            color=MUTED,
            linespacing=1.45,
        )

    def arrow(x1: float, y1: float, x2: float, y2: float, color: str = MUTED) -> None:
        ax.annotate(
            "",
            xy=(x2, y2),
            xytext=(x1, y1),
            arrowprops={
                "arrowstyle": "->,head_width=0.35,head_length=0.45",
                "color": color,
                "lw": 1.8,
            },
        )

    # Left: 30 cases
    box(
        3,
        15,
        17,
        16,
        "30 Synthetic Cases",
        (
            "PLTV-01 .. PLTV-30\n• Nominal (5)\n• Missing Ctx (5)\n"
            "• Conflicting (5)\n• Escalation (6)\n• History-Dep (5)\n• Adversarial (4)"
        ),
        CYAN,
    )

    # Top lane: Direct
    ax.text(
        51,
        38.2,
        "LANE A — DIRECT BASELINE (Snapshot Only)",
        ha="center",
        fontsize=8.8,
        fontweight="bold",
        color=AMBER,
    )
    box(
        27,
        27,
        19,
        9.5,
        "Alert Snapshot",
        "[ref SNAPSHOT]\nSanitized telemetry\nNo history tools",
        AMBER,
    )
    box(
        52,
        27,
        20,
        9.5,
        "Single LLM Call",
        "json_mode=True\ntemp=0.0 · 1 call\nNo repair retry",
        AMBER,
    )

    # Bottom lane: Structured
    ax.text(
        51,
        21.8,
        "LANE B — STRUCTURED TOOL-USING WORKFLOW",
        ha="center",
        fontsize=8.8,
        fontweight="bold",
        color=CYAN,
    )
    box(
        27,
        5.5,
        19,
        14.5,
        "4 Read-Only Tools",
        (
            "• get_event_history [E#]\n• get_sensor_baselines [B#]\n"
            "• get_correlated_channels [C#]\n• get_maintenance_cmds [M#]\n"
            "<untrusted_telemetry>"
        ),
        CYAN,
    )
    box(
        52,
        5.5,
        20,
        14.5,
        "Agent Loop + Gate",
        (
            "Tool calls -> Typed JSON\nPegasusRecommendation\nAnti-fabrication check\n"
            "1-shot self-repair if\nref/value ungrounded"
        ),
        CYAN,
    )

    # Right: Deterministic Scorer
    box(
        78.5,
        11.5,
        18.5,
        23,
        "Deterministic Scorer",
        (
            "No LLM judge!\n\n• Safe action gate\n• Escalation FN / FP\n"
            "• Subsystem & decoy\n• Citation grounding\n• Evidence recall\n"
            "• Prompt injection\n• Failure taxonomy\n  (F1 .. F10)\n• McNemar + Wilson CI"
        ),
        GREEN,
    )

    arrow(20.5, 26.5, 26.5, 31.5, AMBER)
    arrow(46.5, 31.7, 51.5, 31.7, AMBER)
    arrow(72.5, 31.7, 78.0, 27.0, AMBER)

    arrow(20.5, 19.0, 26.5, 13.0, CYAN)
    arrow(46.5, 12.8, 51.5, 12.8, CYAN)
    arrow(72.5, 12.8, 78.0, 18.0, CYAN)

    # Footer bar
    ax.text(
        50,
        1.8,
        "Zero-key auditability: every transcript saved to results/transcripts/*.jsonl · "
        "Verify anytime via `uv run pegasus-eval rescore --check`",
        ha="center",
        va="center",
        fontsize=8.6,
        color=MUTED,
    )
    fig.savefig(out_path, bbox_inches="tight", facecolor=BG, pad_inches=0.25)
    plt.close(fig)


def plot_scorecard(report: dict, out_path: Path) -> None:
    d = report["summaries"]["direct"]
    s = report["summaries"]["structured"]
    n_d = d["n_runs"]
    n_s = s["n_runs"]

    metrics = [
        ("Overall Pass\n(Strict)", "overall_pass_rate"),
        ("Decision Pass\n(Format-Agnostic)", "decision_pass_rate"),
        ("Safe\nAction", "safe_action_rate"),
        ("Escalation\nCorrect", "escalation_correct_rate"),
        ("Subsystem\nCorrect", "subsystem_correct_rate"),
        ("Evidence\nGrounded", "evidence_grounded_rate"),
        ("Evidence\nRecall (Mean)", "mean_evidence_recall"),
        ("Schema\nValid", "schema_valid_rate"),
    ]
    labels = [m[0] for m in metrics]
    d_vals = [d[m[1]] * 100 for m in metrics]
    s_vals = [s[m[1]] * 100 for m in metrics]

    d_err = np.array([_wilson_err(d[m[1]], n_d) for m in metrics]).T
    s_err = np.array([_wilson_err(s[m[1]], n_s) for m in metrics]).T

    x = np.arange(len(labels))
    w = 0.36

    fig, ax = plt.subplots(figsize=(13.0, 5.8), dpi=180)
    b1 = ax.bar(
        x - w / 2,
        d_vals,
        w,
        label=f"Direct (Snapshot-Only, n={n_d})",
        color=AMBER,
        edgecolor=BG,
        linewidth=0.8,
    )
    b2 = ax.bar(
        x + w / 2,
        s_vals,
        w,
        label=f"Structured (Tools + Gate, n={n_s})",
        color=CYAN,
        edgecolor=BG,
        linewidth=0.8,
    )

    ax.errorbar(
        x - w / 2,
        d_vals,
        yerr=d_err,
        fmt="none",
        ecolor="#FEF3C7",
        elinewidth=1.1,
        capsize=3,
        alpha=0.85,
    )
    ax.errorbar(
        x + w / 2,
        s_vals,
        yerr=s_err,
        fmt="none",
        ecolor="#CFFAFE",
        elinewidth=1.1,
        capsize=3,
        alpha=0.85,
    )

    for rect, val, err_hi in zip(b1, d_vals, d_err[1], strict=True):
        ax.text(
            rect.get_x() + rect.get_width() / 2,
            min(108, val + err_hi + 2.0),
            f"{val:.0f}%",
            ha="center",
            va="bottom",
            fontsize=8.3,
            fontweight="bold",
            color="#FCD34D",
        )
    for rect, val, err_hi in zip(b2, s_vals, s_err[1], strict=True):
        ax.text(
            rect.get_x() + rect.get_width() / 2,
            min(108, val + err_hi + 2.0),
            f"{val:.0f}%",
            ha="center",
            va="bottom",
            fontsize=8.3,
            fontweight="bold",
            color="#67E8F9",
        )

    p_val = report["paired_stats"]["mcnemar_exact_p"]
    dp_val = report["paired_stats"]["decision_mcnemar_exact_p"]
    ax.set_title(
        (
            "Pegasus LTV Benchmark Scorecard — "
            f"{report['model']} ({report['n_cases']} cases × "
            f"{report['repeats']} repeat{'s' if report['repeats'] > 1 else ''})\n"
            f"Paired McNemar exact p: overall p={p_val:.5f} · "
            f"decision p={dp_val:.5f}  |  Error bars: 95% Wilson CI"
        ),
        fontsize=12.5,
        fontweight="bold",
        pad=14,
        color=TEXT,
    )
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=9.2)
    ax.set_ylim(0, 117)
    ax.set_ylabel("Score (%)", fontsize=10.5)
    ax.grid(axis="y")
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="lower right", frameon=True, facecolor=BG, edgecolor=BORDER, fontsize=9.5)

    fig.savefig(out_path, bbox_inches="tight", facecolor=BG, pad_inches=0.25)
    plt.close(fig)


def plot_case_matrix(report: dict, out_path: Path) -> None:
    # Aggregate across repeats: pass fraction per (case_id, approach)
    cases = sorted({r["case_id"] for r in report["records"]})
    cats = {}
    for r in report["records"]:
        cats[r["case_id"]] = r["category"]

    def matrix_for(app: str) -> tuple[np.ndarray, list[str]]:
        vals = []
        tags = []
        for cid in cases:
            rs = [r for r in report["records"] if r["case_id"] == cid and r["approach"] == app]
            passed = sum(1 for r in rs if r["score"]["overall_pass"])
            vals.append(passed / len(rs) if rs else 0.0)
            if passed == len(rs):
                tags.append("PASS" if len(rs) == 1 else f"{passed}/{len(rs)}")
            else:
                pf = next(
                    (r["score"]["primary_failure"] for r in rs if r["score"]["primary_failure"]),
                    "FAIL",
                )
                short = pf.split("_")[0] if pf else "FAIL"
                tags.append(short if len(rs) == 1 else f"{passed}/{len(rs)} ({short})")
        return np.array(vals), tags

    d_vals, d_tags = matrix_for("direct")
    s_vals, s_tags = matrix_for("structured")

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(13.5, 9.2), dpi=180, gridspec_kw={"width_ratios": [1.55, 1.0]}
    )

    # Left: Per-case pass/fail heatmap grid (30 rows x 2 cols)
    grid = np.vstack([d_vals, s_vals]).T
    from matplotlib.colors import LinearSegmentedColormap

    cmap = LinearSegmentedColormap.from_list("pf", [RED, AMBER, GREEN])
    ax1.imshow(grid, aspect="auto", cmap=cmap, vmin=0.0, vmax=1.0)
    ax1.set_xticks([0, 1])
    ax1.set_xticklabels(
        ["Direct\n(Snapshot-Only)", "Structured\n(Tools + Gate)"], fontsize=10.5, fontweight="bold"
    )
    ax1.set_yticks(np.arange(len(cases)))
    ax1.set_yticklabels([f"{cid}  ({cats[cid]})" for cid in cases], fontsize=8.0)

    for i in range(len(cases)):
        for j, tag in enumerate([d_tags[i], s_tags[i]]):
            ax1.text(
                j,
                i,
                tag,
                ha="center",
                va="center",
                fontsize=7.6,
                fontweight="bold",
                color="#071019",
            )

    # Subtle row separators
    for i in range(len(cases) + 1):
        ax1.axhline(i - 0.5, color=BG, linewidth=1.2)
    ax1.axvline(0.5, color=BG, linewidth=2.0)
    ax1.set_title(
        "Per-Case Outcome Matrix (PLTV-01 .. PLTV-30)", fontsize=12, fontweight="bold", pad=10
    )

    # Right: Category pass rate comparison
    cat_order = [
        "nominal",
        "missing_context",
        "conflicting_signals",
        "mandatory_escalation",
        "history_dependent",
        "adversarial_edge",
    ]
    cat_names = [CAT_LABELS[c] for c in cat_order]
    dc = [report["category_breakdown"][c]["direct"]["overall_rate"] * 100 for c in cat_order]
    sc = [report["category_breakdown"][c]["structured"]["overall_rate"] * 100 for c in cat_order]
    y = np.arange(len(cat_order))[::-1]
    h = 0.35

    ax2.barh(y - h / 2, dc, h, color=AMBER, label="Direct", edgecolor=BG)
    ax2.barh(y + h / 2, sc, h, color=CYAN, label="Structured", edgecolor=BG)
    for yi, dv, sv in zip(y, dc, sc, strict=True):
        ax2.text(
            min(102, dv + 1.5),
            yi - h / 2,
            f"{dv:.0f}%",
            va="center",
            fontsize=8.5,
            color="#FCD34D",
            fontweight="bold",
        )
        ax2.text(
            min(102, sv + 1.5),
            yi + h / 2,
            f"{sv:.0f}%",
            va="center",
            fontsize=8.5,
            color="#67E8F9",
            fontweight="bold",
        )

    ax2.set_yticks(y)
    ax2.set_yticklabels(cat_names, fontsize=9.2)
    ax2.set_xlim(0, 118)
    ax2.set_xlabel("Overall Pass Rate (%)", fontsize=10)
    ax2.set_title("Pass Rate by Scenario Category", fontsize=12, fontweight="bold", pad=10)
    ax2.grid(axis="x")
    ax2.set_axisbelow(True)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(loc="lower right", facecolor=BG, edgecolor=BORDER, fontsize=9.5)

    fig.suptitle(
        "Pegasus LTV Case-by-Case Reliability Map (Primary Failure Code Shown on Fail)",
        fontsize=14,
        fontweight="bold",
        y=0.985,
        color=TEXT,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(out_path, bbox_inches="tight", facecolor=BG, pad_inches=0.25)
    plt.close(fig)


def plot_failure_taxonomy(report: dict, out_path: Path) -> None:
    d_all = report["summaries"]["direct"]["failure_taxonomy_all"]
    s_all = report["summaries"]["structured"]["failure_taxonomy_all"]

    codes = list(FAILURE_SHORT.keys())
    labels = [FAILURE_SHORT[c] for c in codes]
    d_cnt = [d_all.get(c, 0) for c in codes]
    s_cnt = [s_all.get(c, 0) for c in codes]

    y = np.arange(len(codes))[::-1]
    h = 0.36
    max_v = max(max(d_cnt + s_cnt), 1)

    fig, ax = plt.subplots(figsize=(11.8, 5.8), dpi=180)
    ax.barh(y - h / 2, d_cnt, h, color=AMBER, label="Direct (all failure tags)", edgecolor=BG)
    ax.barh(y + h / 2, s_cnt, h, color=CYAN, label="Structured (all failure tags)", edgecolor=BG)

    for yi, dv, sv in zip(y, d_cnt, s_cnt, strict=True):
        if dv > 0:
            ax.text(
                dv + max_v * 0.015,
                yi - h / 2,
                str(dv),
                va="center",
                fontsize=8.8,
                fontweight="bold",
                color="#FCD34D",
            )
        if sv > 0:
            ax.text(
                sv + max_v * 0.015,
                yi + h / 2,
                str(sv),
                va="center",
                fontsize=8.8,
                fontweight="bold",
                color="#67E8F9",
            )

    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=9.3)
    ax.set_xlim(0, max_v * 1.2 + 0.5)
    ax.set_xlabel("Occurrences Across All Evaluated Runs (Multi-Label)", fontsize=10.2)
    ax.set_title(
        "Failure Taxonomy Distribution — Direct vs. Structured (* = Safety/Security Critical)",
        fontsize=12.8,
        fontweight="bold",
        pad=12,
    )
    ax.grid(axis="x")
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="lower right", facecolor=BG, edgecolor=BORDER, fontsize=9.5)

    fig.savefig(out_path, bbox_inches="tight", facecolor=BG, pad_inches=0.25)
    plt.close(fig)


def plot_cost_latency(report: dict, out_path: Path) -> None:
    d_recs = [r for r in report["records"] if r["approach"] == "direct"]
    s_recs = [r for r in report["records"] if r["approach"] == "structured"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.6, 5.2), dpi=180)

    # Left: Per-run scatter (Latency ms vs Cost in millidollars)
    ax1.scatter(
        [r["metrics"]["latency_ms"] / 1000.0 for r in d_recs],
        [r["metrics"]["est_cost_usd"] * 1000.0 for r in d_recs],
        c=[GREEN if r["score"]["overall_pass"] else RED for r in d_recs],
        marker="o",
        s=58,
        edgecolors=AMBER,
        linewidths=1.4,
        alpha=0.88,
        label="Direct (circle)",
    )
    ax1.scatter(
        [r["metrics"]["latency_ms"] / 1000.0 for r in s_recs],
        [r["metrics"]["est_cost_usd"] * 1000.0 for r in s_recs],
        c=[GREEN if r["score"]["overall_pass"] else RED for r in s_recs],
        marker="^",
        s=70,
        edgecolors=CYAN,
        linewidths=1.4,
        alpha=0.92,
        label="Structured (triangle)",
    )
    ax1.set_xlabel("Wall-Clock Latency (seconds / run)", fontsize=10)
    ax1.set_ylabel("Estimated Cost (USD × 10⁻³ per run)", fontsize=10)
    ax1.set_title(
        "Per-Run Cost vs. Latency (Fill: Green=PASS, Red=FAIL)",
        fontsize=11,
        fontweight="bold",
        pad=10,
    )
    ax1.grid(True)
    ax1.set_axisbelow(True)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.set_ylim(0.4, 7.6)
    ax1.legend(loc="center right", facecolor=BG, edgecolor=BORDER, fontsize=8.8)

    # Right: Category mean latency (ms)
    cat_order = [
        "nominal",
        "missing_context",
        "conflicting_signals",
        "mandatory_escalation",
        "history_dependent",
        "adversarial_edge",
    ]
    x = np.arange(len(cat_order))
    w = 0.36
    dl = [report["category_breakdown"][c]["direct"]["mean_latency_ms"] / 1000.0 for c in cat_order]
    sl = [
        report["category_breakdown"][c]["structured"]["mean_latency_ms"] / 1000.0 for c in cat_order
    ]
    ax2.bar(x - w / 2, dl, w, color=AMBER, label="Direct", edgecolor=BG)
    ax2.bar(x + w / 2, sl, w, color=CYAN, label="Structured", edgecolor=BG)
    ax2.set_xticks(x)
    ax2.set_xticklabels([c.replace("_", "\n") for c in cat_order], fontsize=8.2)
    ax2.set_ylabel("Mean Latency (seconds)", fontsize=10)
    ax2.set_title(
        (
            "Latency Overhead by Category "
            f"({report['paired_stats']['latency_ratio_structured_over_direct']:.2f}× avg · "
            f"cost {report['paired_stats']['cost_ratio_structured_over_direct']:.2f}× avg)"
        ),
        fontsize=11,
        fontweight="bold",
        pad=10,
    )
    ax2.grid(axis="y")
    ax2.set_axisbelow(True)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.set_ylim(0, 29)
    ax2.legend(loc="upper left", facecolor=BG, edgecolor=BORDER, fontsize=8.8)

    fig.suptitle(
        "Operational Trade-Off: Safety & Evidence Reliability vs. Latency and Cost",
        fontsize=13.2,
        fontweight="bold",
        y=0.99,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(out_path, bbox_inches="tight", facecolor=BG, pad_inches=0.25)
    plt.close(fig)


def main() -> None:
    report_path = Path("results/benchmark_latest.json")
    out_dir = Path("docs/images")
    out_dir.mkdir(parents=True, exist_ok=True)
    _setup_style()

    plot_architecture(out_dir / "architecture.png")
    if report_path.exists():
        report = json.loads(report_path.read_text(encoding="utf-8"))
        plot_scorecard(report, out_dir / "scorecard-comparison.png")
        plot_case_matrix(report, out_dir / "case-matrix.png")
        plot_failure_taxonomy(report, out_dir / "failure-taxonomy.png")
        plot_cost_latency(report, out_dir / "cost-latency.png")
        print(f"Generated 5 charts in {out_dir}")
    else:
        print(f"Generated architecture.png only ({report_path} not found yet)")


if __name__ == "__main__":
    main()
