"""
extras/webhooks/core.py — WebhookMessage dataclass, queue API, and sanitization gate.

Queue file: ~/.claude/loadout/webhooks/queue.jsonl
Each line is a JSON-serialized WebhookMessage.

All writes are atomic (temp + os.replace), matching the pattern in
installer/manifest.py and extras/proactive/reminders.py.

CONTRACT.md §20.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from installer._sanitize import sanitize_or_raise

# ---------------------------------------------------------------------------
# Globals
# ---------------------------------------------------------------------------

VALID_TARGETS = {"telegram", "discord", "sms"}

_LOCK = threading.Lock()


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class WebhookMessage:
    id: str
    target: str
    text: str
    created_at: str                # ISO 8601 Z
    sent: bool = False
    error: Optional[str] = None
    sent_at: Optional[str] = None


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------

def queue_path() -> Path:
    """Return the path to the JSONL queue file, creating parent dirs if needed."""
    p = Path.home() / ".claude" / "loadout" / "webhooks" / "queue.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


# ---------------------------------------------------------------------------
# I/O helpers
# ---------------------------------------------------------------------------

def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_all(path: Path) -> list[dict]:
    if not path.exists():
        return []
    entries: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return entries


def _write_all(path: Path, entries: list[dict]) -> None:
    """Atomically rewrite the entire queue file."""
    dir_ = path.parent
    fd, tmp = tempfile.mkstemp(dir=dir_, prefix=".webhook_queue_", suffix=".jsonl")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            for entry in entries:
                f.write(json.dumps(entry, separators=(",", ":")) + "\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _append_entry(path: Path, entry: dict) -> None:
    """Append a single JSONL entry under the lock — no full file read."""
    line = json.dumps(entry, separators=(",", ":")) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)


# ---------------------------------------------------------------------------
# Public queue API
# ---------------------------------------------------------------------------

def enqueue(target: str, text: str) -> dict:
    """Validate, sanitize, and enqueue a webhook message.

    Parameters
    ----------
    target:
        One of "telegram", "discord", "sms".
    text:
        The message body.  Must pass sanitize_or_raise (max 1000 chars,
        no injection patterns).

    Returns
    -------
    The persisted dict representation of the WebhookMessage.

    Raises
    ------
    ValueError
        If target is invalid, text is too long, or text is injection-bearing.
    """
    if target not in VALID_TARGETS:
        raise ValueError(
            f"Invalid target {target!r}. Must be one of: {sorted(VALID_TARGETS)}"
        )
    sanitize_or_raise(text)

    msg = WebhookMessage(
        id=str(uuid.uuid4()),
        target=target,
        text=text,
        created_at=_now_utc(),
        sent=False,
        error=None,
        sent_at=None,
    )
    entry = asdict(msg)
    path = queue_path()
    _append_entry(path, entry)
    return entry


def pending() -> list[dict]:
    """Return all queue entries where sent == False."""
    path = queue_path()
    return [e for e in _read_all(path) if not e.get("sent", False)]


def mark_sent(message_id: str, error: Optional[str] = None) -> None:
    """Flip sent=True (or record error) and set sent_at for the given id.

    Atomic rewrite of the whole queue file.
    """
    path = queue_path()
    with _LOCK:
        entries = _read_all(path)
        for e in entries:
            if e.get("id") == message_id:
                e["sent"] = True
                e["sent_at"] = _now_utc()
                if error is not None:
                    e["error"] = error
        _write_all(path, entries)


def mark_sent_batch(results: list[tuple[str, Optional[str]]]) -> None:
    """Bulk version of mark_sent.

    Each tuple is (message_id, error_or_None). Reads the queue once,
    mutates all matching entries in-memory, writes once. Atomic.
    """
    if not results:
        return
    by_id = {mid: err for mid, err in results}
    path = queue_path()
    now = _now_utc()
    with _LOCK:
        entries = _read_all(path)
        for e in entries:
            if e.get("id") in by_id:
                e["sent"] = True
                e["sent_at"] = now
                err = by_id[e["id"]]
                if err is not None:
                    e["error"] = err
        _write_all(path, entries)


def all_messages(limit: int = 100) -> list[dict]:
    """Return the last *limit* messages regardless of sent state."""
    path = queue_path()
    entries = _read_all(path)
    return entries[-limit:]
