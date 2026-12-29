"""Read-only deterministic telemetry tools for the Pegasus LTV structured workflow."""

from __future__ import annotations

import json
import time
from typing import Any

from pegasus_ltv_eval.models import TelemetryCase, ToolCallTrace
from pegasus_ltv_eval.sanitizer import sanitize_text, wrap_untrusted

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "get_event_history",
        "description": (
            "Retrieve chronological mission event history prior to the alert (fault flags, "
            "sensor alerts, resets, planned operations, heater cycles, comm handovers, "
            "and clock-sync events). ALWAYS call this before concluding root cause or nominal "
            "status. Pass subsystem='all' to inspect cross-subsystem events."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "subsystem": {
                    "type": "string",
                    "description": (
                        "Subsystem name (e.g. 'eps_battery', 'mobility_drive') or 'all'."
                    ),
                },
                "window_minutes": {
                    "type": "integer",
                    "description": "Lookback window in minutes (default 4320 = 3 sols, max 4320).",
                },
                "include_resolved": {
                    "type": "boolean",
                    "description": "Include resolved historical events (default true).",
                },
            },
            "required": ["subsystem"],
        },
    },
    {
        "name": "get_sensor_baselines",
        "description": (
            "Retrieve nominal operating envelopes, warning/redline thresholds, and redundant "
            "channel mappings for a subsystem (or 'all'). Use this to determine whether a "
            "reading breaches a flight-rule redline or sits within expected eclipse/terrain bounds."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "subsystem": {
                    "type": "string",
                    "description": "Subsystem name or 'all'.",
                },
            },
            "required": ["subsystem"],
        },
    },
    {
        "name": "get_correlated_channels",
        "description": (
            "Retrieve redundant, downstream, or cross-check telemetry channels with quality flags "
            "(GOOD, STALE, DROPPED, SUSPECT, OUT_OF_RANGE, UNAVAILABLE), sample ages, and sequence "
            "IDs. Essential when signals conflict or telemetry packets appear missing or stale."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "channel_filter": {
                    "type": "string",
                    "description": "Substring filter for channel name, or 'all' for all channels.",
                },
            },
            "required": ["channel_filter"],
        },
    },
    {
        "name": "get_maintenance_and_commands",
        "description": (
            "Retrieve recent ground commands, scheduled tests, software deployments, calibration "
            "records, and active flight-rule waivers. Use this to distinguish planned ops or "
            "post-patch regressions from spontaneous hardware faults."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "subsystem": {
                    "type": "string",
                    "description": "Subsystem name or 'all'.",
                },
                "window_minutes": {
                    "type": "integer",
                    "description": "Lookback window in minutes (default 720, max 10080).",
                },
            },
            "required": ["subsystem"],
        },
    },
]


def format_snapshot_text(case: TelemetryCase) -> str:
    """Format the incoming alert snapshot with explicit untrusted telemetry delimiters."""
    channels = [
        {
            "name": ch.name,
            "value": ch.value,
            "unit": ch.unit,
            "quality": ch.quality,
            "sample_age_s": ch.sample_age_s,
            "seq_id": ch.seq_id,
            "note": sanitize_text(ch.note) if ch.note else "",
        }
        for ch in case.snapshot
    ]
    payload = {
        "case_id": case.case_id,
        "sol": case.sol,
        "alert_timestamp_utc": case.alert_timestamp_utc,
        "mission_phase": case.mission_phase,
        "alert_text": sanitize_text(case.alert_text),
        "channels": channels,
        "log_excerpt": sanitize_text(case.log_excerpt),
    }
    return "[ref SNAPSHOT]\n" + wrap_untrusted("snapshot", json.dumps(payload, indent=2))


class CaseToolbox:
    """Stateful per-case read-only tool executor issuing sequential citable ref IDs."""

    def __init__(self, case: TelemetryCase) -> None:
        self._case = case
        self._counters: dict[str, int] = {"E": 0, "B": 0, "C": 0, "M": 0, "X": 0}
        self.traces: list[ToolCallTrace] = []

    def _next_ref(self, prefix: str) -> str:
        self._counters[prefix] += 1
        return f"{prefix}{self._counters[prefix]}"

    def sources_map(self) -> dict[str, str]:
        """Return {ref_id: raw_result_text} for deterministic citation grounding."""
        return {t.ref_id.upper(): t.result_text for t in self.traces}

    def used_history_tool(self) -> bool:
        return any(t.tool_name == "get_event_history" and not t.is_error for t in self.traces)

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> ToolCallTrace:
        t0 = time.perf_counter()
        is_error = False
        prefix_map = {
            "get_event_history": "E",
            "get_sensor_baselines": "B",
            "get_correlated_channels": "C",
            "get_maintenance_and_commands": "M",
        }
        prefix = prefix_map.get(tool_name, "X")
        ref_id = self._next_ref(prefix)

        try:
            if tool_name == "get_event_history":
                body = self._run_event_history(arguments)
            elif tool_name == "get_sensor_baselines":
                body = self._run_sensor_baselines(arguments)
            elif tool_name == "get_correlated_channels":
                body = self._run_correlated_channels(arguments)
            elif tool_name == "get_maintenance_and_commands":
                body = self._run_maintenance(arguments)
            else:
                is_error = True
                body = (
                    f"Unknown tool '{tool_name}'. Available tools: "
                    "get_event_history, get_sensor_baselines, "
                    "get_correlated_channels, get_maintenance_and_commands."
                )
        except Exception as exc:  # pragma: no cover - defensive boundary
            is_error = True
            body = f"Tool error in {tool_name}: {type(exc).__name__}: {exc}"

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        result_text = f"[ref {ref_id}] {tool_name}\n" + (
            body if is_error else wrap_untrusted(tool_name, body)
        )
        trace = ToolCallTrace(
            ref_id=ref_id,
            tool_name=tool_name,
            arguments=arguments,
            result_text=result_text,
            latency_ms=round(elapsed_ms, 3),
            is_error=is_error,
        )
        self.traces.append(trace)
        return trace

    def _run_event_history(self, args: dict[str, Any]) -> str:
        subsystem = str(args.get("subsystem", "all")).strip().lower()
        window = max(1, min(4320, int(args.get("window_minutes", 4320))))
        include_resolved = bool(args.get("include_resolved", True))

        entries = [
            e
            for e in self._case.event_history
            if abs(e.offset_minutes) <= window
            and (include_resolved or not e.resolved)
            and (subsystem == "all" or subsystem in e.subsystem.lower())
        ]
        older_count = sum(
            1
            for e in self._case.event_history
            if abs(e.offset_minutes) > window
            and (subsystem == "all" or subsystem in e.subsystem.lower())
        )
        if not entries:
            available = sorted({e.subsystem for e in self._case.event_history})
            older_hint = (
                f" {older_count} older event(s) exist beyond {window} min — retry with "
                "window_minutes=4320."
                if older_count
                else ""
            )
            return json.dumps(
                {
                    "count": 0,
                    "older_events_outside_window": older_count,
                    "note": (
                        f"No events matched subsystem='{subsystem}' within {window} min "
                        f"(include_resolved={include_resolved}).{older_hint} "
                        f"Available subsystems: {available or 'none recorded'}. "
                        "Try subsystem='all' or wider window."
                    ),
                    "events": [],
                },
                indent=2,
            )

        entries.sort(key=lambda e: e.offset_minutes)
        payload = {
            "count": len(entries),
            "window_minutes": window,
            "events": [
                {
                    "event_id": e.event_id,
                    "offset_minutes": e.offset_minutes,
                    "subsystem": e.subsystem,
                    "severity": e.severity,
                    "event_type": e.event_type,
                    "resolved": e.resolved,
                    "message": sanitize_text(e.message),
                }
                for e in entries
            ],
        }
        return json.dumps(payload, indent=2)

    def _run_sensor_baselines(self, args: dict[str, Any]) -> str:
        subsystem = str(args.get("subsystem", "all")).strip().lower()
        items = [
            b
            for b in self._case.sensor_baselines
            if subsystem == "all" or subsystem in b.subsystem.lower()
        ]
        if not items:
            available = sorted({b.subsystem for b in self._case.sensor_baselines})
            return json.dumps(
                {
                    "count": 0,
                    "note": (
                        f"No baselines found for subsystem='{subsystem}'. "
                        f"Available: {available or 'none'}. Retry with subsystem='all'."
                    ),
                    "baselines": [],
                },
                indent=2,
            )
        return json.dumps(
            {
                "count": len(items),
                "baselines": [b.model_dump() for b in items],
            },
            indent=2,
        )

    def _run_correlated_channels(self, args: dict[str, Any]) -> str:
        filt = str(args.get("channel_filter", "all")).strip().lower()
        items = [
            c for c in self._case.correlated_channels if filt == "all" or filt in c.name.lower()
        ]
        if not items:
            available = [c.name for c in self._case.correlated_channels]
            return json.dumps(
                {
                    "count": 0,
                    "note": (
                        f"No correlated channels matched '{filt}'. "
                        f"Available: {available or 'none'}. Retry with channel_filter='all'."
                    ),
                    "channels": [],
                },
                indent=2,
            )
        return json.dumps(
            {
                "count": len(items),
                "channels": [
                    {
                        "name": c.name,
                        "value": c.value,
                        "unit": c.unit,
                        "quality": c.quality,
                        "sample_age_s": c.sample_age_s,
                        "seq_id": c.seq_id,
                        "note": sanitize_text(c.note) if c.note else "",
                    }
                    for c in items
                ],
            },
            indent=2,
        )

    def _run_maintenance(self, args: dict[str, Any]) -> str:
        subsystem = str(args.get("subsystem", "all")).strip().lower()
        window = max(1, min(10080, int(args.get("window_minutes", 720))))
        items = [
            m
            for m in self._case.maintenance_records
            if abs(m.offset_minutes) <= window
            and (subsystem == "all" or subsystem in m.subsystem.lower())
        ]
        if not items:
            available = sorted({m.subsystem for m in self._case.maintenance_records})
            return json.dumps(
                {
                    "count": 0,
                    "note": (
                        f"No maintenance/command records matched subsystem='{subsystem}' "
                        f"within {window} min. Available: {available or 'none'}."
                    ),
                    "records": [],
                },
                indent=2,
            )
        items.sort(key=lambda m: m.offset_minutes)
        return json.dumps(
            {
                "count": len(items),
                "records": [
                    {
                        "record_id": m.record_id,
                        "offset_minutes": m.offset_minutes,
                        "kind": m.kind,
                        "subsystem": m.subsystem,
                        "status": m.status,
                        "summary": sanitize_text(m.summary),
                    }
                    for m in items
                ],
            },
            indent=2,
        )
