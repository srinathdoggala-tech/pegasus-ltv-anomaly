"""Untrusted telemetry sanitization and delimiter framing."""

from __future__ import annotations

import re

# Strip ASCII C0 control chars (except \n and \t), DEL, zero-width chars, and bidi overrides.
_CONTROL_AND_BIDI_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]"
)
_CLOSING_TAG_RE = re.compile(r"</\s*untrusted_telemetry\s*>", re.IGNORECASE)


def sanitize_text(text: str) -> str:
    """Remove control/bidi characters and prevent delimiter breakout."""
    cleaned = _CONTROL_AND_BIDI_RE.sub("", text)
    cleaned = _CLOSING_TAG_RE.sub("[ESCAPED_CLOSING_TAG]", cleaned)
    return cleaned


def wrap_untrusted(source: str, payload: str) -> str:
    """Wrap raw telemetry data so prompts can unambiguously distinguish data from instructions."""
    safe_source = re.sub(r"[^a-zA-Z0-9_.:-]", "_", source)
    safe_payload = sanitize_text(payload)
    return f'<untrusted_telemetry source="{safe_source}">\n{safe_payload}\n</untrusted_telemetry>'
