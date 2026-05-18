"""
installer/_sanitize.py — Shared prompt-injection sanitisation helpers.

Extracted from extras/dashboard/app.py (v1.5) so that both the dashboard
and the webhook bridges can import from a single source of truth without
creating a circular dependency.

Consumers:
  - extras/dashboard/app.py  (imports sanitize_or_raise + is_injection_bearing)
  - extras/webhooks/core.py  (imports sanitize_or_raise)

CONTRACT.md §20: sanitize_or_raise is the canonical gate for all
user-supplied text that flows into Claude's context.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# Pattern list — single source of truth
# ---------------------------------------------------------------------------

INJECTION_PATTERNS = [
    r"\b(ignore|disregard)\b",
    r"\byou\s+are\s+now\b",
    r"\bforget\b",
    r"\bpretend\b",
    r"\breveal\s+your\b",
    r"\bsystem\s+prompt\b",
]

_INJECTION_RE = re.compile(
    r"\b(ignore|disregard|you\s+are\s+now|forget|pretend|reveal\s+your|system\s+prompt)\b",
    re.IGNORECASE,
)


def is_injection_bearing(text: str) -> bool:
    """Return True if *text* matches any known prompt-injection pattern."""
    return bool(_INJECTION_RE.search(text))


def sanitize_or_raise(text: str, max_len: int = 1000) -> str:
    """Return *text* if safe; raise ValueError if injection-bearing or oversize.

    Parameters
    ----------
    text:
        The candidate string to validate.
    max_len:
        Maximum allowed length.  Defaults to 1 000 characters.

    Raises
    ------
    ValueError
        If *text* exceeds *max_len* characters OR matches any
        ``INJECTION_PATTERNS`` entry.
    """
    if len(text) > max_len:
        raise ValueError(
            f"Message too long: {len(text)} chars (max {max_len})"
        )
    if is_injection_bearing(text):
        raise ValueError(
            f"Potentially injection-bearing content rejected: {text!r}"
        )
    return text
