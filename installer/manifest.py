"""
installer/manifest.py — Manifest tracker for Loadout.

Owns reading, writing, and mutating ~/.claude/loadout/manifest.json.
Implements the API defined in CONTRACT.md §3.

All write operations are atomic (temp-file + os.replace) so a crash
mid-write cannot corrupt a previously good manifest.

No external dependencies — stdlib only.
Python 3.11+.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, TypedDict

# ---------------------------------------------------------------------------
# Types (pinned by CONTRACT.md §3)
# ---------------------------------------------------------------------------

ComponentKind = Literal["plugin", "skill", "agent", "hook", "extra"]

LOADOUT_VERSION = "1.0.0"


class Component(TypedDict):
    """A single installed component entry in the manifest."""

    kind: ComponentKind
    id: str
    source: str        # "bundled" or "git+https://..."
    ref: str | None
    install_path: str
    installed_at: str  # ISO 8601 with Z


class Bundle(TypedDict):
    """A bundle entry in the manifest."""

    id: str
    version: str
    installed_at: str  # ISO 8601 with Z


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _now_utc() -> str:
    """Return the current UTC timestamp as an ISO 8601 string with Z suffix."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _detect_platform() -> str:
    """Detect platform string: 'windows', 'darwin', or 'linux'."""
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "darwin"
    return "linux"


def _claude_home_default() -> Path:
    """Return the default ~/.claude path, resolved."""
    return Path.home() / ".claude"


# ---------------------------------------------------------------------------
# Public API (CONTRACT.md §3)
# ---------------------------------------------------------------------------

def manifest_path() -> Path:
    """
    Return the Path to ~/.claude/loadout/manifest.json.

    Creates the parent directory if it does not already exist.
    CONTRACT.md §1 pins this location.
    """
    path = _claude_home_default() / "loadout" / "manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def load() -> dict | None:
    """
    Load and parse the manifest from disk.

    Returns the parsed manifest dict, or None if the manifest file does not
    exist (fresh-install case).  Never raises on a missing file.

    CONTRACT.md §3: 'load() returns None (not raises) if manifest missing'.
    """
    path = manifest_path()
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(
            f"[loadout] WARNING: manifest at {path} is corrupted ({e}); treating as uninstalled.",
            file=sys.stderr,
        )
        return None
    except OSError:
        return None


def init(
    platform: str,
    claude_home: Path,
    settings_backup: Path | None,
    wizard_answers: dict,
) -> dict:
    """
    Create a fresh manifest with empty bundles[] and components[].

    Parameters
    ----------
    platform:
        One of 'windows', 'darwin', 'linux'.  Detected automatically by the
        wizard; callers may pass _detect_platform() if they want the default.
    claude_home:
        Resolved absolute path to ~/.claude.
    settings_backup:
        Absolute path to the settings backup created by settings_merge.backup(),
        or None if there was no prior settings.json.
    wizard_answers:
        The dict returned by wizard.run() — stored verbatim in the manifest.

    Returns the freshly created manifest dict (already persisted to disk).
    CONTRACT.md §3.
    """
    now = _now_utc()
    manifest: dict = {
        "loadout_version": LOADOUT_VERSION,
        "installed_at": now,
        "updated_at": now,
        "platform": platform,
        "claude_home": str(claude_home),
        "settings_backup": str(settings_backup) if settings_backup else None,
        "bundles": [],
        "components": [],
        "extras_enabled": [],
        "wizard_answers": wizard_answers,
    }
    save(manifest)
    return manifest


def add_component(manifest: dict, component: Component) -> dict:
    """
    Append a component entry to manifest['components'] and update updated_at.

    Does NOT call save() — the caller controls write batching.
    CONTRACT.md §3.
    """
    manifest.setdefault("components", []).append(dict(component))
    manifest["updated_at"] = _now_utc()
    return manifest


def add_bundle(manifest: dict, bundle: Bundle) -> dict:
    """
    Upsert a bundle entry in manifest['bundles'] and update updated_at.

    If a bundle with the same id already exists, updates its fields in place
    (idempotent re-install).  If not, appends.  Does NOT call save() — the
    caller controls write batching.
    CONTRACT.md §3.
    """
    existing = next(
        (b for b in manifest.get("bundles", []) if b["id"] == bundle["id"]),
        None,
    )
    if existing:
        existing.update(bundle)
        manifest["updated_at"] = _now_utc()
        return manifest
    manifest.setdefault("bundles", []).append(dict(bundle))
    manifest["updated_at"] = _now_utc()
    return manifest


def save(manifest: dict) -> None:
    """
    Write the manifest to disk atomically.

    Uses a temp file in the same directory as the target, then os.replace()
    so the write is atomic even if the process crashes mid-write.

    CONTRACT.md §3: 'save() MUST be atomic (write to .tmp, then os.replace)'.
    Output is JSON with indent=2 and sort_keys=False, UTF-8.
    """
    path = manifest_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    payload = json.dumps(manifest, indent=2, ensure_ascii=False)

    # Write to a temp file in the same directory so os.replace is atomic
    # (same filesystem, no cross-device move).
    fd, tmp_path = tempfile.mkstemp(
        dir=path.parent,
        prefix=".manifest-",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp_path, path)
    except Exception:
        # Clean up the orphaned temp file if something goes wrong.
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def is_installed(component_id: str) -> bool:
    """
    Return True if a component with the given id exists in the manifest.

    Loads the manifest fresh from disk each call so it reflects the current
    on-disk state.  Returns False if the manifest does not exist yet.
    CONTRACT.md §3.
    """
    current = load()
    if current is None:
        return False
    return any(
        c.get("id") == component_id
        for c in current.get("components", [])
    )
