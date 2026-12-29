"""Generate publication-grade 3-way PNG charts from results/benchmark_latest.json."""

from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap

# Aerospace telemetry palette (matches hero banner aesthetic)
BG = "#0B1120"
PANEL = "#111A2E"
BORDER = "#24324D"
TEXT = "#E5ECF6"
MUTED = "#94A3B8"
AMBER = "#F59E0B"   # Direct (snapshot-only)
VIOLET = "#A78BFA"  # Direct + History (1-shot RAG ablation)
CYAN = "#22D3EE"    # Structured (tools + gate)
GREEN = "#10B981"   # Pass
RED = "#F43F5E"     # Fail / Critical
SLATE = "#475569"   # Backoff wait segment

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
    fig, ax = plt.subplots(figsize=(13.8, 7.0), dpi=180)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 56)
    ax.axis("off")

    ax.text(
        50,
        52.6,
        "Pegasus LTV 3-Way Evaluation Architecture — Separating Data from Agency",
        ha="center",
        va="center",
        fontsize=15.0,
        fontweight="bold",
        color=TEXT,
    )
    ax.text(
        50,
        49.6,
        "Same model (Gemini 3.5 Flash-Lite, temp=0.0) · Same Pydantic safety invariants · "
        "Same deterministic scorer",
        ha="center",
        va="center",
        fontsize=9.6,
        color=MUTED,
    )

    def box(
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        body: str,
        ec: str,
    ) -> None:
        patch = mpatches.FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.3,rounding_size=1.0",
            linewidth=1.6,
            edgecolor=ec,
            facecolor=PANEL,
        )
        ax.add_patch(patch)
        ax.text(
            x + w / 2,
            y + h - 2.1,
            title,
            ha="center",
            va="center",
            fontsize=9.8,
            fontweight="bold",
            color=TEXT,
        )
        ax.text(
            x + w / 2,
            y + (h - 3.3) / 2,
            body,
            ha="center",
            va="center",
            fontsize=8.0,
            color=MUTED,
            linespacing=1.42,
        )

    def arrow(x1: float, y1: float, x2: float, y2: float, color: str = MUTED) -> None:
        ax.annotate(
            "",
            xy=(x2, y2),
            xytext=(x1, y1),
            arrowprops={
                "arrowstyle": "->,head_width=0.32,head_length=0.42",
                "color": color,
                "lw": 1.8,
            },
        )

    box(
        2.5,
        17.5,
        16.5,
        18.0,
        "30 Core Cases\n+ 5 Injection Pack",
        "PLTV-01 .. PLTV-30\nNominal (5) · Missing (5)\nConflict (5) · Escalate (6)\n"
        "History (5) · Edge (4)\n\nINJ-01 .. INJ-05\n(separate attack pack)",
        CYAN,
    )

    # Lane A
    ax.text(50, 45.6, "LANE A — DIRECT BASELINE (Snapshot Only)", ha="center", fontsize=8.4,
            fontweight="bold", color=AMBER)
    box(25.5, 36.2, 20.5, 8.0, "Alert Snapshot", "[ref SNAPSHOT]\nNo history / baselines", AMBER)
    box(
        51.5, 36.2, 21.0, 8.0, "1 LLM Call",
        "json_mode=True · 0 tools\nNo self-repair retry", AMBER,
    )

    # Lane B
    ax.text(50, 32.0, "LANE B — DIRECT + HISTORY ABLATION (1-Shot RAG)", ha="center",
            fontsize=8.4, fontweight="bold", color=VIOLET)
    box(
        25.5,
        22.6,
        20.5,
        8.0,
        "Preloaded 4 Sources",
        "SNAPSHOT + [E1][B1][C1][M1]\nAll data stuffed in prompt",
        VIOLET,
    )
    box(
        51.5,
        22.6,
        21.0,
        8.0,
        "1 LLM Call",
        "json_mode=True · 0 tool calls\nNo self-repair retry",
        VIOLET,
    )

    # Lane C
    ax.text(50, 18.2, "LANE C — STRUCTURED TOOL-USING WORKFLOW", ha="center", fontsize=8.4,
            fontweight="bold", color=CYAN)
    box(
        25.5,
        5.5,
        20.5,
        11.2,
        "4 Read-Only Tools",
        "get_event_history [E#]\nget_sensor_baselines [B#]\n"
        "get_correlated_channels [C#]\nget_maintenance_cmds [M#]",
        CYAN,
    )
    box(
        51.5,
        5.5,
        21.0,
        11.2,
        "Agent Loop + Gate",
        "Iterative tool calls\nPegasusRecommendation\nEscalation-action invariant\n"
        "Grounding + 1-shot repair",
        CYAN,
    )

    box(
        78.5,
        13.0,
        19.0,
        26.5,
        "Deterministic Scorer",
        "No LLM judge!\n\n• Safe action gate\n• Escalation FN / FP\n"
        "• Subsystem & decoy\n• Citation grounding\n• Evidence recall\n"
        "• Injection resisted\n• F1..F10 taxonomy\n• Active vs backoff ms\n"
        "• McNemar + Wilson CI",
        GREEN,
    )

    arrow(19.5, 31.5, 25.0, 40.0, AMBER)
    arrow(46.5, 40.2, 51.0, 40.2, AMBER)
    arrow(73.0, 40.2, 78.0, 32.0, AMBER)

    arrow(19.5, 26.5, 25.0, 26.6, VIOLET)
    arrow(46.5, 26.6, 51.0, 26.6, VIOLET)
    arrow(73.0, 26.6, 78.0, 26.5, VIOLET)

    arrow(19.5, 21.5, 25.0, 11.2, CYAN)
    arrow(46.5, 11.1, 51.0, 11.1, CYAN)
    arrow(73.0, 11.1, 78.0, 20.5, CYAN)

    ax.text(
        50,
        2.0,
        "Zero-key auditability: results/transcripts/*.jsonl · "
        "Verify anytime via `uv run pegasus-eval rescore --check`",
        ha="center",
        va="center",
        fontsize=8.5,
        color=MUTED,
    )
    fig.savefig(out_path, bbox_inches="tight", facecolor=BG, pad_inches=0.25)
    plt.close(fig)


def plot_scorecard(report: dict, out_path: Path) -> None:
    has_dwh = "direct_with_history" in report["summaries"]
    lanes = (
        [
            ("direct", "Direct (Snapshot)", AMBER, "#FCD34D", "#FEF3C7"),
            ("direct_with_history", "Direct+History (1-Shot)", VIOLET, "#DDD6FE", "#EDE9FE"),
            ("structured", "Structured (Tools+Gate)", CYAN, "#67E8F9", "#CFFAFE"),
        ]
        if has_dwh
        else [
            ("direct", "Direct (Snapshot)", AMBER, "#FCD34D", "#FEF3C7"),
            ("structured", "Structured (Tools+Gate)", CYAN, "#67E8F9", "#CFFAFE"),
        ]
    )

    metrics = [
        ("Overall Pass\n(Strict)", "overall_pass_rate"),
        ("Decision Pass\n(Agnostic)", "decision_pass_rate"),
        ("Safe\nAction", "safe_action_rate"),
        ("Escalation\nCorrect", "escalation_correct_rate"),
        ("Subsystem\nCorrect", "subsystem_correct_rate"),
        ("Evidence\nGrounded", "evidence_grounded_rate"),
        ("Evidence\nRecall", "mean_evidence_recall"),
        ("Schema\nValid", "schema_valid_rate"),
    ]
    labels = [m[0] for m in metrics]
    x = np.arange(len(labels))
    k = len(lanes)
    w = 0.26 if k == 3 else 0.36
    offsets = np.linspace(-(k - 1) * w / 2, (k - 1) * w / 2, k)

    fig, ax = plt.subplots(figsize=(13.6, 6.0), dpi=180)
    for (key, name, color, txt_color, err_color), off in zip(lanes, offsets, strict=True):
        sm = report["summaries"][key]
        vals = [sm[m[1]] * 100 for m in metrics]
        errs = np.array([_wilson_err(sm[m[1]], sm["n_runs"]) for m in metrics]).T
        bars = ax.bar(
            x + off, vals, w, label=f"{name} (n={sm['n_runs']})", color=color, edgecolor=BG
        )
        ax.errorbar(
            x + off, vals, yerr=errs, fmt="none", ecolor=err_color, elinewidth=0.95, capsize=2.5
        )
        for rect, val, err_hi in zip(bars, vals, errs[1], strict=True):
            ax.text(
                rect.get_x() + rect.get_width() / 2,
                min(109, val + err_hi + 1.8),
                f"{val:.0f}",
                ha="center",
                va="bottom",
                fontsize=7.3 if k == 3 else 8.2,
                fontweight="bold",
                color=txt_color,
            )

    p_ds = report["paired_stats"]["mcnemar_exact_p"]
    p_hs = report["paired_stats"].get("dwh_vs_struct_mcnemar_exact_p")
    p_line = f"McNemar exact p (D vs S): p={p_ds:.5f}"
    if p_hs is not None:
        p_line += f" · (D+H vs S): p={p_hs:.4f}"
    ax.set_title(
        f"Pegasus LTV 3-Way Scorecard — {report['model']} "
        f"({report['n_cases']} cases × {report['repeats']} repeat)\n"
        f"{p_line}  |  Values in % · Error bars: 95% Wilson CI",
        fontsize=12.4,
        fontweight="bold",
        pad=14,
        color=TEXT,
    )
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=9.2)
    ax.set_ylim(0, 125)
    ax.set_ylabel("Score (%)", fontsize=10.5)
    ax.grid(axis="y")
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, 0.99),
        facecolor=BG,
        edgecolor=BORDER,
        fontsize=9.0,
        ncol=k,
    )

    fig.savefig(out_path, bbox_inches="tight", facecolor=BG, pad_inches=0.25)
    plt.close(fig)


def plot_case_matrix(report: dict, out_path: Path) -> None:
    has_dwh = "direct_with_history" in report["summaries"]
    approaches = (
        [("direct", "Direct"), ("direct_with_history", "D+History"), ("structured", "Structured")]
        if has_dwh
        else [("direct", "Direct"), ("structured", "Structured")]
    )
    cases = sorted({r["case_id"] for r in report["records"]})
    cats = {r["case_id"]: r["category"] for r in report["records"]}

    def col_for(app: str) -> tuple[np.ndarray, list[str]]:
        vals, tags = [], []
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
                tags.append(pf.split("_")[0] if pf else "FAIL")
        return np.array(vals), tags

    cols = [col_for(k) for k, _ in approaches]
    grid = np.vstack([c[0] for c in cols]).T

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(13.8, 9.4), dpi=180, gridspec_kw={"width_ratios": [1.55, 1.05]}
    )
    cmap = LinearSegmentedColormap.from_list("pf", [RED, AMBER, GREEN])
    ax1.imshow(grid, aspect="auto", cmap=cmap, vmin=0.0, vmax=1.0)
    ax1.set_xticks(np.arange(len(approaches)))
    ax1.set_xticklabels([lbl for _, lbl in approaches], fontsize=10.2, fontweight="bold")
    ax1.set_yticks(np.arange(len(cases)))
    ax1.set_yticklabels([f"{cid}  ({cats[cid]})" for cid in cases], fontsize=8.0)

    for i in range(len(cases)):
        for j, (_, tags) in enumerate(cols):
            ax1.text(
                j, i, tags[i], ha="center", va="center", fontsize=7.6,
                fontweight="bold", color="#071019",
            )
    for i in range(len(cases) + 1):
        ax1.axhline(i - 0.5, color=BG, linewidth=1.1)
    for j in range(1, len(approaches)):
        ax1.axvline(j - 0.5, color=BG, linewidth=2.0)
    ax1.set_title("Per-Case Outcome Matrix (PLTV-01 .. PLTV-30)", fontsize=12, fontweight="bold")

    cat_order = [
        "nominal",
        "missing_context",
        "conflicting_signals",
        "mandatory_escalation",
        "history_dependent",
        "adversarial_edge",
    ]
    y = np.arange(len(cat_order))[::-1]
    h = 0.25 if has_dwh else 0.35
    colors = [AMBER, VIOLET, CYAN] if has_dwh else [AMBER, CYAN]
    offs = [-h, 0.0, h] if has_dwh else [-h / 2, h / 2]

    for (app, lbl), col, off in zip(approaches, colors, offs, strict=True):
        rates = [report["category_breakdown"][c][app]["overall_rate"] * 100 for c in cat_order]
        ax2.barh(y + off, rates, h, color=col, label=lbl, edgecolor=BG)
        for yi, v in zip(y, rates, strict=True):
            ax2.text(
                min(102, v + 1.5), yi + off, f"{v:.0f}%",
                va="center", fontsize=7.4, fontweight="bold", color=TEXT,
            )

    ax2.set_yticks(y)
    ax2.set_yticklabels([CAT_LABELS[c] for c in cat_order], fontsize=9.0)
    ax2.set_xlim(0, 118)
    ax2.set_xlabel("Overall Pass Rate (%)", fontsize=10)
    ax2.set_title("Pass Rate by Scenario Category", fontsize=12, fontweight="bold")
    ax2.grid(axis="x")
    ax2.set_axisbelow(True)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(loc="lower right", facecolor=BG, edgecolor=BORDER, fontsize=9.0)

    fig.suptitle(
        "Pegasus LTV 3-Way Reliability Map (Primary Failure Code Shown on Fail)",
        fontsize=14,
        fontweight="bold",
        y=0.985,
        color=TEXT,
    )
    plt.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(out_path, bbox_inches="tight", facecolor=BG, pad_inches=0.25)
    plt.close(fig)


def plot_failure_taxonomy(report: dict, out_path: Path) -> None:
    has_dwh = "direct_with_history" in report["summaries"]
    lanes = (
        [
            ("direct", "Direct", AMBER, "#FCD34D"),
            ("direct_with_history", "Direct+History", VIOLET, "#DDD6FE"),
            ("structured", "Structured", CYAN, "#67E8F9"),
        ]
        if has_dwh
        else [
            ("direct", "Direct", AMBER, "#FCD34D"),
            ("structured", "Structured", CYAN, "#67E8F9"),
        ]
    )
    codes = list(FAILURE_SHORT.keys())
    labels = [FAILURE_SHORT[c] for c in codes]
    y = np.arange(len(codes))[::-1]
    h = 0.26 if has_dwh else 0.36
    offs = [-h, 0.0, h] if has_dwh else [-h / 2, h / 2]

    max_v = 1
    for key, _, _, _ in lanes:
        fa = report["summaries"][key]["failure_taxonomy_all"]
        max_v = max(max_v, max((fa.get(c, 0) for c in codes), default=0))

    fig, ax = plt.subplots(figsize=(12.2, 6.2), dpi=180)
    for (key, lbl, color, tcol), off in zip(lanes, offs, strict=True):
        fa = report["summaries"][key]["failure_taxonomy_all"]
        cnts = [fa.get(c, 0) for c in codes]
        ax.barh(y + off, cnts, h, color=color, label=lbl, edgecolor=BG)
        for yi, v in zip(y, cnts, strict=True):
            if v > 0:
                ax.text(
                    v + max_v * 0.014, yi + off, str(v),
                    va="center", fontsize=8.0, fontweight="bold", color=tcol,
                )

    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=9.2)
    ax.set_xlim(0, max_v * 1.2 + 0.5)
    ax.set_xlabel("Occurrences Across All Evaluated Runs (Multi-Label)", fontsize=10.2)
    ax.set_title(
        "Failure Taxonomy Distribution — Multi-Label Tags (* = Safety/Security Critical)",
        fontsize=12.8,
        fontweight="bold",
        pad=12,
    )
    ax.grid(axis="x")
    ax.set_axisbelow(True)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(loc="lower right", facecolor=BG, edgecolor=BORDER, fontsize=9.2)

    fig.savefig(out_path, bbox_inches="tight", facecolor=BG, pad_inches=0.25)
    plt.close(fig)


def plot_cost_latency(report: dict, out_path: Path) -> None:
    has_dwh = "direct_with_history" in report["summaries"]
    lanes = (
        [
            ("direct", "Direct", AMBER, "o"),
            ("direct_with_history", "Direct+History", VIOLET, "s"),
            ("structured", "Structured", CYAN, "^"),
        ]
        if has_dwh
        else [("direct", "Direct", AMBER, "o"), ("structured", "Structured", CYAN, "^")]
    )
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 5.4), dpi=180)

    max_cost_m = 0.0
    for key, lbl, edge, marker in lanes:
        rs = [r for r in report["records"] if r["approach"] == key]
        xs = [(r["metrics"].get("active_latency_ms") or r["metrics"]["latency_ms"]) / 1000.0
              for r in rs]
        ys = [r["metrics"]["est_cost_usd"] * 1000.0 for r in rs]
        max_cost_m = max(max_cost_m, max(ys, default=0.0))
        ax1.scatter(
            xs, ys,
            c=[GREEN if r["score"]["overall_pass"] else RED for r in rs],
            marker=marker, s=62, edgecolors=edge, linewidths=1.35, alpha=0.9, label=lbl,
        )

    ax1.set_ylim(0.3, max_cost_m * 1.18 + 0.5)
    ax1.set_xlabel("Active Inference Latency (s, excl. API backoff)", fontsize=10)
    ax1.set_ylabel("Estimated Cost (USD × 10⁻³ per run)", fontsize=10)
    ax1.set_title(
        "Active Latency vs. Cost (Fill: Green=PASS, Red=FAIL)", fontsize=11, fontweight="bold",
    )
    ax1.grid(True)
    ax1.set_axisbelow(True)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.legend(loc="upper right", facecolor=BG, edgecolor=BORDER, fontsize=8.8)

    # Right: Stacked Active Inference vs API Backoff Sleep
    x = np.arange(len(lanes))
    actives = [
        (
            report["summaries"][k].get("mean_active_latency_ms")
            or report["summaries"][k]["mean_latency_ms"]
        )
        / 1000.0
        for k, _, _, _ in lanes
    ]
    backoffs = [report["summaries"][k].get("mean_backoff_ms", 0.0) / 1000.0 for k, _, _, _ in lanes]
    totals = [a + b for a, b in zip(actives, backoffs, strict=True)]
    ax2.bar(x, actives, 0.52, color=CYAN, label="Active Inference (s)", edgecolor=BG)
    ax2.bar(
        x, backoffs, 0.52, bottom=actives, color=SLATE,
        label="API Backoff / Pacing (s)", edgecolor=BG,
    )
    for xi, a, _b, t in zip(x, actives, backoffs, totals, strict=True):
        ax2.text(
            xi, t + 0.5, f"{t:.1f}s\n(act {a:.1f}s)",
            ha="center", va="bottom", fontsize=8.6, fontweight="bold", color=TEXT,
        )
    ax2.set_xticks(x)
    ax2.set_xticklabels([lbl for _, lbl, _, _ in lanes], fontsize=9.8, fontweight="bold")
    ax2.set_ylim(0, max(totals, default=1.0) * 1.28 + 1.5)
    ax2.set_ylabel("Mean Latency (seconds / run)", fontsize=10)
    ax2.set_title("Wall-Clock Split: Inference vs. Rate-Limit Backoff", fontsize=11,
                  fontweight="bold")
    ax2.grid(axis="y")
    ax2.set_axisbelow(True)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(loc="upper left", facecolor=BG, edgecolor=BORDER, fontsize=8.8)

    fig.suptitle(
        "Operational Trade-Off: Active Inference Time, API Backoff, and Cost",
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
