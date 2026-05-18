"""tests/test_proactive_hooks.py — Smoke tests for PS/sh proactive hooks (W4 patch).

Test 2: session_start_hook.ps1 output schema (Windows only).
Test 3: stop_hook.sh smoke (Unix only).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).parent.parent
_PROACTIVE_DIR = _REPO_ROOT / "extras" / "proactive"


def _iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# Test 2: session_start_hook.ps1 output schema (Windows only)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(sys.platform != "win32", reason="PowerShell hook — Windows only")
def test_session_start_hook_ps1_output_schema(tmp_path):
    """session_start_hook.ps1 emits correct JSON and marks the entry fired."""
    # Pre-populate queue with one entry scheduled 1 day in the past.
    queue_dir = tmp_path / ".claude" / "loadout"
    queue_dir.mkdir(parents=True)
    queue_file = queue_dir / "checkin_queue.jsonl"

    past_time = _iso_z(datetime.now(timezone.utc) - timedelta(days=1))
    entry = {
        "id": "test-hook-id-001",
        "scheduled_for": past_time,
        "kind": "test",
        "message": "Hello from test hook",
        "fired": False,
    }
    queue_file.write_text(json.dumps(entry) + "\n", encoding="utf-8")

    hook_script = _PROACTIVE_DIR / "session_start_hook.ps1"

    env = os.environ.copy()
    env["USERPROFILE"] = str(tmp_path)

    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(hook_script),
        ],
        input="{}",
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )

    assert result.returncode == 0, (
        f"session_start_hook.ps1 exited {result.returncode}.\n"
        f"stdout: {result.stdout!r}\nstderr: {result.stderr!r}"
    )

    stdout = result.stdout.strip()
    assert stdout, "session_start_hook.ps1 produced no output for a pending entry"

    parsed = json.loads(stdout)
    assert "hookSpecificOutput" in parsed, f"Missing hookSpecificOutput: {parsed!r}"
    assert "additionalContext" in parsed["hookSpecificOutput"], (
        f"Missing additionalContext: {parsed!r}"
    )
    assert "Hello from test hook" in parsed["hookSpecificOutput"]["additionalContext"]

    # Verify fired was flipped to True in the queue file.
    updated_lines = queue_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(updated_lines) == 1, f"Expected 1 line in queue, got {len(updated_lines)}"
    updated_entry = json.loads(updated_lines[0])
    assert updated_entry["fired"] is True, (
        f"Expected fired=True after hook ran, got {updated_entry!r}"
    )


# ---------------------------------------------------------------------------
# Test 3: stop_hook.sh smoke (Unix only)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(sys.platform == "win32", reason="Bash hook — Unix only")
def test_stop_hook_sh_creates_queue_entry(tmp_path):
    """stop_hook.sh creates the queue file with exactly one valid JSON line."""
    hook_script = _PROACTIVE_DIR / "stop_hook.sh"

    env = os.environ.copy()
    env["HOME"] = str(tmp_path)

    result = subprocess.run(
        ["bash", str(hook_script)],
        input="{}",
        capture_output=True,
        text=True,
        env=env,
        timeout=10,
    )

    assert result.returncode == 0, (
        f"stop_hook.sh exited {result.returncode}.\n"
        f"stdout: {result.stdout!r}\nstderr: {result.stderr!r}"
    )

    queue_file = tmp_path / ".claude" / "loadout" / "checkin_queue.jsonl"
    assert queue_file.exists(), "stop_hook.sh did not create the queue file"

    lines = [l.strip() for l in queue_file.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 1, f"Expected 1 queue entry, got {len(lines)}: {lines!r}"

    entry = json.loads(lines[0])
    assert "id" in entry
    assert "scheduled_for" in entry
    assert entry.get("kind") == "session_followup"
    assert entry.get("fired") is False
