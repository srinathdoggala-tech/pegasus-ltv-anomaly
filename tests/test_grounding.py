from pegasus_ltv_eval.grounding import value_in_text, verify_citations
from pegasus_ltv_eval.models import EvidenceItem


def test_value_in_text_boundary_safety() -> None:
    text = "case_id=PLTV-01 voltage=94.8 V count=100 cell_delta=215 mV"
    assert value_in_text("94.8", text) is True
    assert value_in_text("94.8 V", text) is True
    assert value_in_text("215", text) is True
    assert value_in_text("215 mV", text) is True
    assert value_in_text("100", text) is True
    # Crucial boundary checks: small numbers must NOT trivially match larger numbers or IDs
    assert value_in_text("1", text) is False
    assert value_in_text("2", text) is False
    assert value_in_text("94.82", text) is True  # true rounding tolerance (<=0.05 on float)
    assert value_in_text("99.9", text) is False  # must NOT fuzz-match integer 100
    assert value_in_text("99.99", text) is False
    assert value_in_text("PLTV-01", text) is True
    assert value_in_text("EVT-9999", text) is False


def test_value_in_text_unit_glued_numbers() -> None:
    # Real bug caught in Round 3 PLTV-15 transcript: "delta_t=0.8C"
    text = "THERM: rad_in=47.0C rad_out=46.2C delta_t=0.8C press=112kPa lat=140ms"
    assert value_in_text("0.8C", text) is True
    assert value_in_text("0.8", text) is True
    assert value_in_text("112 kPa", text) is True
    assert value_in_text("140ms", text) is True
    assert value_in_text("0.9C", text) is False


def test_value_in_text_percent_equivalence() -> None:
    assert value_in_text("50%", "error_rate: 0.5") is True
    assert value_in_text("0.5", "uptime_loss: 50%") is True
    assert value_in_text("25%", "error_rate: 0.5") is False


def test_verify_citations_flags_missing_refs_and_wrong_ref_hints() -> None:
    sources = {
        "SNAPSHOT": '{"eps_bus_voltage_v": 94.8}',
        "E1": '{"event_id": "EVT-1001", "note": "shadow entry"}',
    }
    evidence = [
        EvidenceItem(ref_id="SNAPSHOT", source_tool="snapshot", claim="bus v", cited_value="94.8"),
        EvidenceItem(
            ref_id="E1", source_tool="get_event_history", claim="wrong", cited_value="94.8"
        ),
        EvidenceItem(
            ref_id="E9", source_tool="get_event_history", claim="ghost", cited_value="foo"
        ),
    ]
    res = verify_citations(evidence, sources)
    assert res.total_citations == 3
    assert res.grounded_citations == 1
    assert res.missing_refs == ["E9"]
    assert len(res.ungrounded_values) == 1
    assert "actually in SNAPSHOT" in res.ungrounded_values[0]
