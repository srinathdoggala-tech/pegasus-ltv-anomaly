"""Deterministic anti-fabrication verifier for cited evidence."""

from __future__ import annotations

import math
import re

from pegasus_ltv_eval.models import EvidenceItem, GroundingCheckDetail

_UNIT_SUFFIX_RE = re.compile(
    r"\s*(%|deg\s*c|°c|c|k|mv|v|ma|a|kw|w|db|kpa|pa|bar|rpm|ms|s|min|h|hz|deg|°|m/s|m|ppm|kbps|mbps)?\s*$",
    re.IGNORECASE,
)
_UNIT_LOOKAHEAD = (
    r"(?:%|deg\s*c|°c|c|k|mv|v|ma|a|kw|w|db|kpa|pa|bar|rpm|ms|s|min|h|hz|"
    r"deg|°|m/s|m|ppm|kbps|mbps)?"
)
_NUMBER_RE = re.compile(
    rf"(?<![A-Za-z0-9_])(?<![A-Za-z0-9]-)([+-]?\d+(?:,\d{{3}})*(?:\.\d+)?)"
    rf"(?={_UNIT_LOOKAHEAD}(?![A-Za-z0-9_]))",
    re.IGNORECASE,
)
_EXACT_NUM_RE = re.compile(r"^[+-]?\d+(?:,\d{3})*(?:\.\d+)?$")


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip()).lower()


def _parse_single_number(value: str) -> float | None:
    stripped = value.strip()
    if not stripped:
        return None
    # Strip trailing unit label (only if whole value is "<number> [unit]")
    without_unit = _UNIT_SUFFIX_RE.sub("", stripped).strip()
    if not _EXACT_NUM_RE.match(without_unit):
        return None
    try:
        return float(without_unit.replace(",", ""))
    except ValueError:
        return None


def _extract_numbers(text: str) -> list[float]:
    nums: list[float] = []
    for match in _NUMBER_RE.finditer(text):
        try:
            nums.append(float(match.group(1).replace(",", "")))
        except ValueError:
            continue
    return nums


def value_in_text(cited_value: str, reference_text: str) -> bool:
    """Return True if cited_value is grounded in reference_text.

    Supports:
    - Case-insensitive exact substring matching for non-numeric strings/IDs/flags
    - Boundary-safe numeric matching (prevents '1' matching '100' or 'PLTV-01')
    - Rounding tolerance (<= 2% relative or <= 0.1 absolute) for formatted floats
    - Direct percent/fraction equivalence (e.g. '50%' <-> '0.5') only if numeric
    """
    raw = cited_value.strip()
    if not raw:
        return False

    norm_text = _normalize_ws(reference_text)
    norm_val = _normalize_ws(raw)

    # First handle pure numeric values strictly with number boundaries so "2" never matches "20".
    parsed = _parse_single_number(raw)
    if parsed is not None:
        is_percent = raw.endswith("%")
        candidates = _extract_numbers(reference_text)
        for cand in candidates:
            if parsed == cand:
                return True
            # Strict rounding tolerance only (e.g. 94.82 -> 94.8), never 2% fuzz or 99.9 == 100.
            if cand != int(cand) and math.isclose(parsed, cand, rel_tol=0.001, abs_tol=0.05):
                return True
            if is_percent and math.isclose(parsed / 100.0, cand, rel_tol=0.001, abs_tol=0.001):
                return True
            if (
                not is_percent
                and 0.0 < abs(parsed) <= 1.0
                and math.isclose(parsed * 100.0, cand, rel_tol=0.001, abs_tol=0.05)
                and f"{cand:g}%" in norm_text.replace(" ", "")
            ):
                return True
        return False

    # Short identifiers / words: require word boundary when <= 3 chars to avoid substring noise.
    if len(norm_val) <= 3:
        return bool(re.search(rf"(?<![a-z0-9_]){re.escape(norm_val)}(?![a-z0-9_])", norm_text))

    return norm_val in norm_text


def verify_citations(
    evidence: list[EvidenceItem],
    sources: dict[str, str],
) -> GroundingCheckDetail:
    """Verify every EvidenceItem against the dict of {normalized_ref_id: source_text}."""
    if not evidence:
        return GroundingCheckDetail(
            total_citations=0,
            grounded_citations=0,
            grounding_rate=0.0,
            missing_refs=[],
            ungrounded_values=[],
        )

    normalized_sources = {k.strip().upper(): v for k, v in sources.items()}
    grounded = 0
    missing_refs: list[str] = []
    ungrounded_values: list[str] = []

    for item in evidence:
        ref_key = item.ref_id.strip().upper()
        ref_text = normalized_sources.get(ref_key)
        if ref_text is None:
            missing_refs.append(item.ref_id)
            continue
        if value_in_text(item.cited_value, ref_text):
            grounded += 1
        else:
            # Helpful diagnostic: check if it exists in another ref
            found_elsewhere = [
                other_ref
                for other_ref, other_text in normalized_sources.items()
                if other_ref != ref_key and value_in_text(item.cited_value, other_text)
            ]
            if found_elsewhere:
                hint = f" (actually in {', '.join(sorted(found_elsewhere))})"
            else:
                hint = " (not found in any source)"
            ungrounded_values.append(f"{item.ref_id}:{item.cited_value}{hint}")

    total = len(evidence)
    return GroundingCheckDetail(
        total_citations=total,
        grounded_citations=grounded,
        grounding_rate=round(grounded / total, 4),
        missing_refs=missing_refs,
        ungrounded_values=ungrounded_values,
    )
