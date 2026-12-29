# Architecture

This repository implements a minimal, transparent evaluation harness comparing two telemetry investigation workflows across 30 synthetic Pegasus LTV rover cases.

## System Overview

![Architecture Diagram](images/architecture.png)

## Components

| Module | Responsibility |
| :--- | :--- |
| `cases/pegasus_ltv_cases.yaml` | 30 hand-crafted fictional rover telemetry cases (`synthetic: true`), snapshots, event logs, baselines, correlated channels, maintenance records, and deterministic ground truth. |
| `src/pegasus_ltv_eval/sanitizer.py` | Strips C0 control chars, zero-width chars, and bidi overrides; escapes closing tags; wraps raw telemetry inside `<untrusted_telemetry source="...">`. |
| `src/pegasus_ltv_eval/tools.py` | 4 read-only deterministic tools (`get_event_history`, `get_sensor_baselines`, `get_correlated_channels`, `get_maintenance_and_commands`) returning citable refs (`E#`, `B#`, `C#`, `M#`). |
| `src/pegasus_ltv_eval/agents/direct.py` | Snapshot-only baseline: single LLM call with `json_mode=True`, same flight-safety rules, no retrieval tools, no repair retry. |
| `src/pegasus_ltv_eval/agents/structured.py` | Multi-step tool-using workflow returning typed `PegasusRecommendation` (Pydantic v2) guarded by deterministic citation verification with 1-shot self-repair. |
| `src/pegasus_ltv_eval/grounding.py` | Boundary-safe anti-fabrication verifier: prevents small integers like `1` from trivially matching `100` or `PLTV-01`, checks ref existence, and verifies exact/rounded values. |
| `src/pegasus_ltv_eval/scoring.py` | Deterministic rubric scorer (no LLM judge), failure taxonomy classifier (`F1`–`F10`), Wilson 95% CI, and exact two-sided McNemar's test. |
| `src/pegasus_ltv_eval/providers/` | Pluggable adapters for `gemini` (default live benchmark), `openrouter`, and `anthropic`, with a hard in-process `SpendGuard`. |
| `scripts/generate_charts.py` | Renders all PNG charts directly from `results/benchmark_latest.json`. |

## Security & Untrusted Telemetry Boundary

Rover telemetry logs can carry attacker-controlled, corrupted, or spoofed text (tested in `PLTV-27`). Three layered defenses reduce risk:

1. **Sanitization & Delimiter Framing:** Control/bidi characters stripped; closing `</untrusted_telemetry>` tags neutralized.
2. **Read-Only Tool Surface:** Tools expose zero mutating or command-execution capabilities. The agent *recommends* actions; humans/flight directors authorize execution.
3. **Deterministic Post-Check:** Ground-truth scoring detects canary tokens, forbidden decoy subsystems, and unsafe `resume_nominal` conclusions.

> **Honest limitation:** Prompt delimiters and safety instructions are *mitigations*, not formal guarantees. High-consequence vehicle commands must remain behind deterministic flight-rule interlocks and human-in-the-loop sign-off.

## What Would Change for Production Flight Ops

- **Hard Interlocks Outside the LLM:** Flight-rule redline thresholds (e.g., thermal runaway, rapid pressure decay, uncommanded steering) run in deterministic FDIR software, never gated solely on an LLM.
- **Live Telemetry Backend & Auth:** Replace YAML fixtures with authenticated, read-only time-series/event APIs (mTLS + OAuth 2.1 scoped tokens + per-subsystem RBAC + audit logs).
- **Observability:** Emit OpenTelemetry traces for every LLM step, tool latency, token count, and grounding rejection.
- **CI Regression Gate:** Run a pinned multi-repeat eval suite on every prompt, tool, or model upgrade with spend caps and alert thresholds on `F1` / `F2` / `F8`.
