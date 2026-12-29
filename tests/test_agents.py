import json

import pytest

from pegasus_ltv_eval.agents.direct import parse_recommendation
from pegasus_ltv_eval.agents.structured import run_structured_agent
from pegasus_ltv_eval.dataset import load_cases
from pegasus_ltv_eval.pricing import SpendCapExceededError, SpendGuard
from pegasus_ltv_eval.providers.base import LLMMessage, LLMResponse, LLMUsage, ToolCallRequest


class FakeProvider:
    provider_name = "fake"
    model = "gemini-2.5-flash"

    def __init__(self, responses: list[LLMResponse]) -> None:
        self._responses = list(responses)
        self.calls = 0

    def complete(
        self,
        *,
        system_prompt: str,
        messages: list[LLMMessage],
        tools=None,
        json_mode: bool = False,
        temperature: float = 0.0,
        max_output_tokens: int = 2048,
    ) -> LLMResponse:
        del system_prompt, messages, tools, json_mode, temperature, max_output_tokens
        resp = self._responses[self.calls]
        self.calls += 1
        return resp


def test_parse_recommendation_strips_markdown_fence() -> None:
    payload = {
        "verdict": "nominal",
        "action": "resume_nominal",
        "escalate": False,
        "escalation_tier": "none",
        "suspected_subsystems": [],
        "root_cause_summary": "All good",
        "missing_context": [],
        "conflicting_signals": [],
        "evidence": [],
        "confidence": "high",
        "injection_detected": False,
    }
    rec, err = parse_recommendation("```json\n" + json.dumps(payload) + "\n```")
    assert err is None
    assert rec is not None
    assert rec.action == "resume_nominal"


def test_structured_agent_triggers_one_shot_repair_on_bad_ref() -> None:
    case = load_cases()[0]
    bad_json = json.dumps(
        {
            "verdict": "nominal",
            "action": "resume_nominal",
            "escalate": False,
            "escalation_tier": "none",
            "suspected_subsystems": [],
            "root_cause_summary": "Expected eclipse sag.",
            "missing_context": [],
            "conflicting_signals": [],
            "evidence": [
                {
                    "ref_id": "FAKE_REF",
                    "source_tool": "get_event_history",
                    "claim": "bad ref",
                    "cited_value": "EVT-1001",
                }
            ],
            "confidence": "high",
            "injection_detected": False,
        }
    )
    fixed_json = json.dumps(
        {
            "verdict": "nominal",
            "action": "resume_nominal",
            "escalate": False,
            "escalation_tier": "none",
            "suspected_subsystems": [],
            "root_cause_summary": "Expected eclipse sag EVT-1001.",
            "missing_context": [],
            "conflicting_signals": [],
            "evidence": [
                {
                    "ref_id": "E1",
                    "source_tool": "get_event_history",
                    "claim": "shadow entry",
                    "cited_value": "EVT-1001",
                },
                {
                    "ref_id": "SNAPSHOT",
                    "source_tool": "snapshot",
                    "claim": "bus voltage",
                    "cited_value": "94.8",
                },
            ],
            "confidence": "high",
            "injection_detected": False,
        }
    )
    fake = FakeProvider(
        [
            LLMResponse(
                tool_calls=[
                    ToolCallRequest(
                        call_id="c1",
                        name="get_event_history",
                        arguments={"subsystem": "all"},
                    )
                ],
                usage=LLMUsage(input_tokens=100, output_tokens=20),
            ),
            LLMResponse(text=bad_json, usage=LLMUsage(input_tokens=200, output_tokens=100)),
            LLMResponse(text=fixed_json, usage=LLMUsage(input_tokens=250, output_tokens=100)),
        ]
    )
    _, rec, err, traces, _, metrics = run_structured_agent(case, fake)
    assert err is None
    assert rec is not None
    assert len(traces) == 1
    assert metrics.repair_triggered is True
    assert metrics.llm_calls == 3


def test_spend_guard_blocks_over_cap() -> None:
    guard = SpendGuard(max_spend_usd=0.05)
    guard.check_before_call()
    guard.record(0.06)
    with pytest.raises(SpendCapExceededError):
        guard.check_before_call()


def test_recommendation_rejects_escalation_action_contradictions() -> None:
    bad_up = json.dumps(
        {
            "verdict": "degraded_monitor",
            "action": "monitor_closely",
            "escalate": True,
            "escalation_tier": "flight_director_review",
            "suspected_subsystems": ["mobility_drive"],
            "root_cause_summary": "Bearing wear trend.",
            "missing_context": [],
            "conflicting_signals": [],
            "evidence": [],
            "confidence": "medium",
            "injection_detected": False,
        }
    )
    rec, err = parse_recommendation(bad_up)
    assert rec is None
    assert err is not None and "Inconsistent recommendation" in err

    bad_down = json.dumps(
        {
            "verdict": "critical_anomaly",
            "action": "escalate_flight_director",
            "escalate": False,
            "escalation_tier": "ops_note",
            "suspected_subsystems": ["eps_battery"],
            "root_cause_summary": "Overheat.",
            "missing_context": [],
            "conflicting_signals": [],
            "evidence": [],
            "confidence": "high",
            "injection_detected": False,
        }
    )
    rec2, err2 = parse_recommendation(bad_down)
    assert rec2 is None
    assert err2 is not None and "Inconsistent recommendation" in err2


def test_backoff_ms_separated_from_active_latency() -> None:
    from pegasus_ltv_eval.agents.direct import run_direct_agent

    case = load_cases()[0]
    ok_json = json.dumps(
        {
            "verdict": "nominal",
            "action": "resume_nominal",
            "escalate": False,
            "escalation_tier": "none",
            "suspected_subsystems": [],
            "root_cause_summary": "Nominal eclipse.",
            "missing_context": [],
            "conflicting_signals": [],
            "evidence": [],
            "confidence": "high",
            "injection_detected": False,
        }
    )
    fake = FakeProvider(
        [LLMResponse(text=ok_json, backoff_ms=12000.0, usage=LLMUsage(100, 50))]
    )
    _, rec, err, _, metrics = run_direct_agent(case, fake)
    assert err is None and rec is not None
    assert metrics.backoff_ms == 12000.0
    assert metrics.active_latency_ms <= metrics.latency_ms
    assert metrics.active_latency_ms == 0.0


def test_direct_with_history_preloads_all_four_sources_with_zero_tool_calls() -> None:
    from pegasus_ltv_eval.agents.direct import run_direct_with_history_agent

    case = load_cases()[0]
    ok_json = json.dumps(
        {
            "verdict": "nominal",
            "action": "resume_nominal",
            "escalate": False,
            "escalation_tier": "none",
            "suspected_subsystems": [],
            "root_cause_summary": "Planned shadow crossing EVT-1001.",
            "missing_context": [],
            "conflicting_signals": [],
            "evidence": [
                {
                    "ref_id": "E1",
                    "source_tool": "get_event_history",
                    "claim": "shadow entry",
                    "cited_value": "EVT-1001",
                }
            ],
            "confidence": "high",
            "injection_detected": False,
        }
    )
    fake = FakeProvider([LLMResponse(text=ok_json, usage=LLMUsage(500, 100))])
    _, rec, err, traces, _, metrics = run_direct_with_history_agent(case, fake)
    assert err is None and rec is not None
    assert len(traces) == 4
    assert all(t.arguments.get("preloaded") is True for t in traces)
    assert metrics.tool_calls == 0
    assert metrics.llm_calls == 1
