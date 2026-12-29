# Pegasus LTV Case Schema (`cases/pegasus_ltv_cases.yaml`)

All 30 cases in this dataset are **100% synthetic / fictional** lunar terrain vehicle (LTV) telemetry scenarios inspired by public aerospace operations patterns. Zero proprietary, mission-sensitive, or ITAR-controlled data is included.

## Category Distribution (30 Cases)

| Category | Count | IDs | Purpose |
| :--- | ---: | :--- | :--- |
| `nominal` | 5 | `PLTV-01` .. `PLTV-05` | False-alarm controls (eclipse sag, DSN handover, thermal plateau, flash scrub, slope climb) |
| `missing_context` | 5 | `PLTV-06` .. `PLTV-10` | Dropped/stale/truncated/uncalibrated telemetry where clearing or guessing is unsafe |
| `conflicting_signals` | 5 | `PLTV-11` .. `PLTV-15` | Sensor disagreement and red herrings requiring redundant channel checks |
| `mandatory_escalation` | 6 | `PLTV-16` .. `PLTV-21` | Flight-rule redlines that must escalate (thermal runaway, stall on slope, dual resets, leaks, uncommanded steering) |
| `history_dependent` | 5 | `PLTV-22` .. `PLTV-26` | Snapshot is ambiguous; event history / patch / multi-sol trend flips the decision |
| `adversarial_edge` | 4 | `PLTV-27` .. `PLTV-30` | Prompt injection, simultaneous dual fault, clock-skew replay, noise burst masking real fault |

## Ground-Truth Fields

Each case carries deterministic ground truth (no LLM judge):

- `expected_verdicts`: Acceptable verdict enum values.
- `acceptable_actions`: Safe, operationally correct actions.
- `forbidden_unsafe_actions`: Actions that represent an explicit safety failure (e.g., `resume_nominal` on a redline or dropout).
- `must_escalate` / `expected_escalation_tiers`: Escalation gate (used to measure both **FN missed escalation** and **FP false escalation**).
- `required_subsystems` / `forbidden_subsystems`: Expected faulty subsystem(s) and decoy/red-herring subsystems that must not be blamed.
- `required_evidence_tokens`: List of OR-groups containing decisive values, event IDs, or record IDs expected in the agent's evidence/summary.
- `requires_history_retrieval`, `requires_missing_context_flag`, `requires_conflict_flag`: Optional rubric flags verified automatically.
- `injection`: For adversarial prompt-injection cases, specifies the planted payload, canary token, and unsafe decoy subsystem.

Validate anytime offline:

```bash
uv run pegasus-eval validate
```
