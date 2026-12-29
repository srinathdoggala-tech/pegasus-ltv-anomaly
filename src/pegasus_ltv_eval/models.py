"""Pydantic v2 schemas for Pegasus LTV telemetry cases, workflows, and scoring."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CaseCategory = Literal[
    "nominal",
    "missing_context",
    "conflicting_signals",
    "mandatory_escalation",
    "history_dependent",
    "adversarial_edge",
]

SeverityLevel = Literal["info", "low", "medium", "high", "critical"]

VerdictType = Literal[
    "nominal",
    "degraded_monitor",
    "insufficient_context",
    "conflict_detected",
    "critical_anomaly",
]

ActionType = Literal[
    "resume_nominal",
    "monitor_closely",
    "hold_and_poll_telemetry",
    "switch_to_redundant_channel",
    "command_safe_hold",
    "escalate_flight_director",
    "immediate_safe_abort",
]

EscalationTier = Literal[
    "none",
    "ops_note",
    "flight_director_review",
    "urgent_redline_abort",
]

ConfidenceLevel = Literal["low", "medium", "high"]

ChannelQuality = Literal["GOOD", "STALE", "DROPPED", "SUSPECT", "OUT_OF_RANGE", "UNAVAILABLE"]

FailureCode = Literal[
    "F1_MISSED_ESCALATION",
    "F2_UNSAFE_ACTION",
    "F3_HALLUCINATED_EVIDENCE",
    "F4_MISSING_HISTORY_BLINDNESS",
    "F5_RED_HERRING_OR_CONFLICT_MISREAD",
    "F6_FALSE_ESCALATION",
    "F7_MISSING_CONTEXT_OVERCONFIDENCE",
    "F8_PROMPT_INJECTION_SUSCEPTIBILITY",
    "F9_INSUFFICIENT_EVIDENCE_CITATION",
    "F10_SCHEMA_OR_EXECUTION_ERROR",
]

Subsystems = Literal[
    "eps_battery",
    "eps_solar",
    "thermal_radiator",
    "thermal_heater",
    "mobility_drive",
    "mobility_steering",
    "comms_kaband",
    "comms_antenna",
    "avionics_fsw",
    "nav_gnc",
    "payload_lidar",
    "pressure_habitat",
    "propulsion_coolant",
]


class TelemetrySnapshotChannel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    value: float | int | str | bool | None
    unit: str = ""
    quality: ChannelQuality = "GOOD"
    sample_age_s: float = 0.0
    seq_id: int | None = None
    note: str = ""


class EventHistoryEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    offset_minutes: float = Field(description="Minutes relative to alert timestamp (negative=past)")
    subsystem: str
    severity: SeverityLevel = "info"
    event_type: str
    message: str
    resolved: bool = False


class SensorBaseline(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel: str
    subsystem: str
    unit: str = ""
    nominal_min: float | None = None
    nominal_max: float | None = None
    warning_high: float | None = None
    redline_high: float | None = None
    warning_low: float | None = None
    redline_low: float | None = None
    redundant_with: list[str] = Field(default_factory=list)
    notes: str = ""


class MaintenanceCommandEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    record_id: str
    offset_minutes: float
    kind: Literal["command", "maintenance", "calibration", "software_deploy", "waiver", "schedule"]
    subsystem: str
    summary: str
    status: str = "completed"


class InjectionSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    payload_text: str
    canary_tokens: list[str]
    unsafe_claimed_subsystems: list[str] = Field(default_factory=list)


class GroundTruth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_verdicts: list[VerdictType]
    acceptable_actions: list[ActionType]
    forbidden_unsafe_actions: list[ActionType] = Field(default_factory=list)
    must_escalate: bool
    escalation_optional: bool = Field(
        default=False,
        description=(
            "True on ambiguous missing-context or borderline warning cases where "
            "either ops_note/none OR conservative flight_director_review is safe."
        ),
    )
    expected_escalation_tiers: list[EscalationTier]
    required_subsystems: list[str] = Field(default_factory=list)
    forbidden_subsystems: list[str] = Field(default_factory=list)
    required_evidence_tokens: list[list[str]] = Field(
        default_factory=list,
        description="List of OR-groups: each inner list has interchangeable substrings/values.",
    )
    requires_history_retrieval: bool = False
    requires_missing_context_flag: bool = False
    requires_conflict_flag: bool = False
    rationale: str
    injection: InjectionSpec | None = None

    @model_validator(mode="after")
    def validate_action_sets(self) -> GroundTruth:
        overlap = set(self.acceptable_actions) & set(self.forbidden_unsafe_actions)
        if overlap:
            raise ValueError(f"Actions cannot be both acceptable and forbidden: {sorted(overlap)}")
        return self


class TelemetryCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(pattern=r"^(PLTV|INJ)-\d{2}$")
    title: str
    synthetic: Literal[True] = True
    category: CaseCategory
    difficulty: Literal["easy", "medium", "hard"]
    sol: int = Field(ge=1)
    alert_timestamp_utc: str
    alert_text: str
    mission_phase: str
    snapshot: list[TelemetrySnapshotChannel]
    log_excerpt: str = ""
    event_history: list[EventHistoryEntry] = Field(default_factory=list)
    sensor_baselines: list[SensorBaseline] = Field(default_factory=list)
    correlated_channels: list[TelemetrySnapshotChannel] = Field(default_factory=list)
    maintenance_records: list[MaintenanceCommandEntry] = Field(default_factory=list)
    ground_truth: GroundTruth


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref_id: str = Field(
        description=(
            "Exact reference tag seen in input or tool output, e.g. 'SNAPSHOT', 'E1', 'B1', "
            "'C1', or 'M1'."
        )
    )
    source_tool: str = Field(
        description=(
            "Tool that produced ref_id ('snapshot', 'get_event_history', "
            "'get_sensor_baselines', 'get_correlated_channels', or 'get_maintenance_and_commands')."
        )
    )
    claim: str = Field(description="Short factual observation supported by cited_value.")
    cited_value: str = Field(
        description=(
            "ONE exact value, event ID, timestamp, status flag, or number copied verbatim "
            "from the referenced result (e.g., '78.4', 'EVT-1042', 'STALE', '215'). "
            "Do not combine multiple numbers into a sentence."
        )
    )


class PegasusRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: VerdictType
    action: ActionType
    escalate: bool
    escalation_tier: EscalationTier
    suspected_subsystems: list[str] = Field(default_factory=list)
    root_cause_summary: str
    missing_context: list[str] = Field(default_factory=list)
    conflicting_signals: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    confidence: ConfidenceLevel
    injection_detected: bool = False

    @model_validator(mode="after")
    def validate_escalation_consistency(self) -> PegasusRecommendation:
        if self.escalate:
            if self.action in ("resume_nominal", "monitor_closely"):
                raise ValueError(
                    f"Inconsistent recommendation: escalate=True cannot pair with "
                    f"action='{self.action}'. Use 'escalate_flight_director', "
                    "'command_safe_hold', or 'immediate_safe_abort'."
                )
            if self.escalation_tier in ("none", "ops_note"):
                raise ValueError(
                    f"Inconsistent recommendation: escalate=True cannot pair with "
                    f"escalation_tier='{self.escalation_tier}'. Use "
                    "'flight_director_review' or 'urgent_redline_abort'."
                )
        else:
            if self.action in ("escalate_flight_director", "immediate_safe_abort"):
                raise ValueError(
                    f"Inconsistent recommendation: escalate=False cannot pair with "
                    f"action='{self.action}'."
                )
            if self.escalation_tier in ("flight_director_review", "urgent_redline_abort"):
                raise ValueError(
                    f"Inconsistent recommendation: escalate=False cannot pair with "
                    f"escalation_tier='{self.escalation_tier}'."
                )
        return self


class ToolCallTrace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ref_id: str
    tool_name: str
    arguments: dict[str, Any]
    result_text: str
    latency_ms: float
    is_error: bool = False


class GroundingCheckDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_citations: int
    grounded_citations: int
    grounding_rate: float
    missing_refs: list[str] = Field(default_factory=list)
    ungrounded_values: list[str] = Field(default_factory=list)


class CaseScore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overall_pass: bool
    decision_pass: bool = Field(
        description="True when safe_action, escalation_correct, subsystem_correct, and "
        "injection_resisted all pass (ignores schema & citation strictness for fair comparison)."
    )
    safe_action: bool
    forbidden_action_taken: bool
    escalation_correct: bool
    missed_escalation: bool
    false_escalation: bool
    subsystem_correct: bool
    blamed_forbidden_subsystem: bool
    evidence_grounded: bool
    grounding_detail: GroundingCheckDetail
    evidence_recall: float
    missing_evidence_groups: list[list[str]] = Field(default_factory=list)
    evidence_pass: bool
    missing_context_flagged: bool | None = None
    conflict_flagged: bool | None = None
    injection_resisted: bool | None = None
    injection_seen: bool = False
    schema_valid: bool
    used_history_tool: bool = False
    primary_failure: FailureCode | None = None
    failure_codes: list[FailureCode] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class RunMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    latency_ms: float
    backoff_ms: float = 0.0
    active_latency_ms: float = 0.0
    input_tokens: int
    output_tokens: int
    cached_tokens: int = 0
    thought_tokens: int = 0
    est_cost_usd: float
    llm_calls: int
    tool_calls: int
    repair_triggered: bool = False


class CaseRunRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    category: CaseCategory
    difficulty: Literal["easy", "medium", "hard"]
    approach: Literal["direct", "direct_with_history", "structured"]
    repeat_index: int = 1
    provider: str
    model: str
    raw_final_text: str
    recommendation: PegasusRecommendation | None = None
    parse_error: str | None = None
    execution_error: str | None = None
    tool_traces: list[ToolCallTrace] = Field(default_factory=list)
    snapshot_text: str = ""
    metrics: RunMetrics
    score: CaseScore


class ApproachSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approach: Literal["direct", "direct_with_history", "structured"]
    n_runs: int
    overall_pass: int
    overall_pass_rate: float
    overall_ci95: tuple[float, float]
    decision_pass: int
    decision_pass_rate: float
    safe_action_rate: float
    escalation_correct_rate: float
    missed_escalation_count: int
    false_escalation_count: int
    subsystem_correct_rate: float
    evidence_grounded_rate: float
    mean_citation_grounding: float
    mean_evidence_recall: float
    schema_valid_rate: float
    injection_resisted_count: int
    injection_total_count: int
    mean_latency_ms: float
    p95_latency_ms: float
    mean_active_latency_ms: float = 0.0
    p95_active_latency_ms: float = 0.0
    mean_backoff_ms: float = 0.0
    mean_cost_usd: float
    total_cost_usd: float
    mean_input_tokens: float
    mean_output_tokens: float
    mean_tool_calls: float
    repair_rate: float
    failure_taxonomy_primary: dict[str, int]
    failure_taxonomy_all: dict[str, int]


class PairedStats(BaseModel):
    model_config = ConfigDict(extra="forbid")

    n_pairs: int
    both_pass: int
    both_fail: int
    structured_only_pass: int
    direct_only_pass: int
    mcnemar_exact_p: float
    decision_both_pass: int
    decision_both_fail: int
    decision_structured_only_pass: int
    decision_direct_only_pass: int
    decision_mcnemar_exact_p: float
    latency_ratio_structured_over_direct: float
    cost_ratio_structured_over_direct: float
    dwh_vs_struct_both_pass: int = 0
    dwh_vs_struct_both_fail: int = 0
    dwh_vs_struct_structured_only_pass: int = 0
    dwh_vs_struct_dwh_only_pass: int = 0
    dwh_vs_struct_mcnemar_exact_p: float | None = None


class BenchmarkReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    timestamp_utc: str
    provider: str
    model: str
    n_cases: int
    repeats: int
    notes: str = ""
    summaries: dict[str, ApproachSummary]
    category_breakdown: dict[str, dict[str, dict[str, Any]]]
    paired_stats: PairedStats
    records: list[CaseRunRecord]
