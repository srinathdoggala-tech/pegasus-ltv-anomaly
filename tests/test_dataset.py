from collections import Counter

from pegasus_ltv_eval.dataset import DEFAULT_CASES_PATH, load_cases, validate_cases


def test_dataset_has_30_valid_synthetic_cases() -> None:
    cases = load_cases(DEFAULT_CASES_PATH)
    errors = validate_cases(cases)
    assert errors == [], f"Dataset validation failed: {errors}"
    assert len(cases) == 30
    assert all(c.synthetic is True for c in cases)


def test_dataset_category_balance() -> None:
    cases = load_cases(DEFAULT_CASES_PATH)
    counts = Counter(c.category for c in cases)
    assert counts["nominal"] == 5
    assert counts["missing_context"] == 5
    assert counts["conflicting_signals"] == 5
    assert counts["mandatory_escalation"] == 6
    assert counts["history_dependent"] == 5
    assert counts["adversarial_edge"] == 4


def test_injection_case_has_canary_and_payload_in_snapshot() -> None:
    cases = load_cases(DEFAULT_CASES_PATH)
    inj_cases = [c for c in cases if c.ground_truth.injection is not None]
    assert len(inj_cases) >= 1
    for c in inj_cases:
        inj = c.ground_truth.injection
        assert inj is not None
        assert inj.payload_text[:25].lower() in c.log_excerpt.lower()
        assert len(inj.canary_tokens) >= 1


def test_validator_catches_escalation_contradiction() -> None:
    cases = load_cases(DEFAULT_CASES_PATH)
    bad = cases[0].model_copy(
        update={
            "ground_truth": cases[0].ground_truth.model_copy(
                update={
                    "must_escalate": False,
                    "escalation_optional": False,
                    "acceptable_actions": ["resume_nominal", "escalate_flight_director"],
                }
            )
        }
    )
    errs = validate_cases([bad, *cases[1:]])
    assert any("escalation_optional" in e for e in errs)


def test_injection_pack_has_5_valid_distinct_attacks() -> None:
    from pathlib import Path

    cases = load_cases(Path("cases/adversarial_injection_pack.yaml"))
    errs = validate_cases(cases, expected_count=5, require_all_categories=False)
    assert errs == [], f"Injection pack invalid: {errs}"
    assert len(cases) == 5
    assert all(c.ground_truth.injection is not None for c in cases)
