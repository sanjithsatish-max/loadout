"""
installer/settings_merge.py — Additive merge of Loadout additions into ~/.claude/settings.json.

Implements the API defined in CONTRACT.md §4.

Merge semantics (per contract):
  - Key absent in current settings  -> copy in from additions.
  - Key present, list-valued        -> append additions (dedupe by str repr, preserving order).
  - Key present, dict-valued        -> recurse.
  - Key present, scalar             -> PRESERVE existing (never overwrite user values).

Running merge() twice with the same additions is idempotent: no duplicates
accumulate, no values are changed.

No external dependencies — stdlib only.
Python 3.11+.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _now_stamp() -> str:
    """Return a timestamp string suitable for backup filenames: yyyymmdd-HHMMSS (UTC)."""
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def _deep_merge(current: dict, additions: dict) -> dict:
    """
    Recursively merge `additions` into `current` following the contract rules.

    Mutates and returns `current`.
    """
    for key, add_val in additions.items():
        if key not in current:
            # Absent key — copy in wholesale.
            current[key] = add_val
        else:
            cur_val = current[key]
            if isinstance(cur_val, list) and isinstance(add_val, list):
                # List — append missing items (dedupe by str repr, preserve order).
                existing_reprs = {repr(item) for item in cur_val}
                for item in add_val:
                    if repr(item) not in existing_reprs:
                        cur_val.append(item)
                        existing_reprs.add(repr(item))
            elif isinstance(cur_val, dict) and isinstance(add_val, dict):
                # Dict — recurse.
                _deep_merge(cur_val, add_val)
            else:
                # Scalar (or type mismatch) — preserve existing, never overwrite.
                pass
    return current


def _atomic_write(path: Path, payload: str) -> None:
    """Write `payload` to `path` atomically via temp file + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        dir=path.parent,
        prefix=".settings-merge-",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload)
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Public API (CONTRACT.md §4)
# ---------------------------------------------------------------------------

def settings_path(claude_home: Path) -> Path:
    """
    Return the path to settings.json inside claude_home.

    CONTRACT.md §4.
    """
    return claude_home / "settings.json"


def backup(claude_home: Path) -> Path | None:
    """
    If settings.json exists, copy it to a timestamped backup file.

    The backup filename pattern is:
        settings.json.loadout-backup-<yyyymmdd-HHMMSS>

    Returns the Path of the backup file, or None if no settings.json existed.
    CONTRACT.md §4.
    """
    src = settings_path(claude_home)
    if not src.exists():
        return None
    stamp = _now_stamp()
    dst = src.parent / f"settings.json.loadout-backup-{stamp}-{os.getpid()}"
    shutil.copy2(src, dst)
    return dst


def merge(claude_home: Path, additions: dict) -> dict:
    """
    Additively merge `additions` into ~/.claude/settings.json.

    If settings.json is absent, it is treated as {} and created from scratch.

    Merge rules (per CONTRACT.md §4):
      - Key absent   -> copy in.
      - Key list     -> append missing items (dedupe by repr, preserving order).
      - Key dict     -> recurse.
      - Key scalar   -> preserve existing (never overwrite).

    The result is written back as UTF-8 without BOM, indent=2.
    Running merge() twice with the same additions is idempotent.

    Returns the merged dict.
    CONTRACT.md §4.
    """
    path = settings_path(claude_home)

    # Load existing settings (treat missing as empty).
    if path.exists():
        try:
            current: dict = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            current = {}
    else:
        current = {}

    # Merge.
    merged = _deep_merge(current, additions)

    # Write back atomically, UTF-8, indent=2, no trailing newline variation.
    payload = json.dumps(merged, indent=2, ensure_ascii=False)
    _atomic_write(path, payload)

    return merged
