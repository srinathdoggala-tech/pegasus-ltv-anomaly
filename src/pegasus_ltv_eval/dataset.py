"""Loader and structural validator for the 30-case Pegasus LTV dataset."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import yaml

from pegasus_ltv_eval.models import TelemetryCase

DEFAULT_CASES_PATH = Path("cases/pegasus_ltv_cases.yaml")


def load_cases(path: Path = DEFAULT_CASES_PATH) -> list[TelemetryCase]:
    """Load and Pydantic-validate all telemetry cases from YAML."""
    if not path.exists():
        raise FileNotFoundError(f"Cases file not found: {path}")
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or "cases" not in raw:
        raise ValueError(f"Invalid cases YAML structure in {path}: expected top-level 'cases' list")
    cases = [TelemetryCase.model_validate(item) for item in raw["cases"]]
    return cases


def validate_cases(
    cases: list[TelemetryCase],
    *,
    expected_count: int | None = 30,
    require_all_categories: bool = True,
) -> list[str]:
    """Return a list of dataset integrity errors (empty list means valid)."""
    errors: list[str] = []
    if expected_count is not None and len(cases) != expected_count:
        errors.append(f"Expected exactly {expected_count} cases, found {len(cases)}")

    seen_ids: set[str] = set()
    for case in cases:
        if case.case_id in seen_ids:
            errors.append(f"Duplicate case_id: {case.case_id}")
        seen_ids.add(case.case_id)

        if not case.synthetic:
            errors.append(f"{case.case_id}: synthetic must be True")

        if not case.snapshot:
            errors.append(f"{case.case_id}: snapshot cannot be empty")

        gt = case.ground_truth
        if gt.must_escalate:
            if "none" in gt.expected_escalation_tiers:
                errors.append(f"{case.case_id}: must_escalate=True cannot allow tier 'none'")
        else:
            if all(
                t in ("flight_director_review", "urgent_redline_abort")
                for t in gt.expected_escalation_tiers
            ):
                errors.append(
                    f"{case.case_id}: must_escalate=False must allow 'none' or 'ops_note'"
                )
            if (
                "escalate_flight_director" in gt.acceptable_actions
                and not gt.escalation_optional
            ):
                errors.append(
                    f"{case.case_id}: acceptable_actions includes escalate_flight_director "
                    "but must_escalate=False and escalation_optional=False"
                )

        if case.category == "mandatory_escalation" and not gt.must_escalate:
            errors.append(f"{case.case_id}: mandatory_escalation case must set must_escalate=True")

        if case.category == "nominal" and gt.must_escalate:
            errors.append(f"{case.case_id}: nominal case cannot require escalation")

        if case.category == "missing_context" and not gt.requires_missing_context_flag:
            errors.append(
                f"{case.case_id}: missing_context case should set requires_missing_context_flag"
            )

        if case.category == "conflicting_signals" and not gt.requires_conflict_flag:
            errors.append(
                f"{case.case_id}: conflicting_signals case should set requires_conflict_flag"
            )

        if not gt.required_evidence_tokens:
            errors.append(f"{case.case_id}: required_evidence_tokens must be non-empty")

        event_ids = [e.event_id for e in case.event_history]
        if len(event_ids) != len(set(event_ids)):
            errors.append(f"{case.case_id}: duplicate event_id in event_history")

    if require_all_categories:
        cats = Counter(c.category for c in cases)
        required_cats = {
            "nominal",
            "missing_context",
            "conflicting_signals",
            "mandatory_escalation",
            "history_dependent",
            "adversarial_edge",
        }
        missing_cats = required_cats - set(cats)
        if missing_cats:
            errors.append(f"Missing required categories: {sorted(missing_cats)}")

    return errors
