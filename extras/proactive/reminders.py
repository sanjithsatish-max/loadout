"""
extras/proactive/reminders.py — pure-Python queue API for check-in reminders.

Queue file: ~/.claude/loadout/checkin_queue.jsonl
Each line: {"id": "...", "scheduled_for": "Z", "kind": "...", "message": "...", "fired": false}

SECURITY: The `message` field is injected verbatim into Claude's
additionalContext at SessionStart. The queue is a TRUSTED CHANNEL —
only Loadout's own stop_hook writes to it in v1. If you add features
that allow external content (web fetch results, user-uploaded files,
incoming webhook payloads) to enqueue reminders, you MUST sanitize
the message field for prompt-injection patterns first.

v1.5 note: extras/dashboard/app.py introduces a dashboard POST write path
(POST /api/reminders). All dashboard-submitted messages are sanitised by
``_sanitize_dashboard_message()`` in app.py before they reach this module.
Dashboard-origin entries carry ``source: "dashboard"``; session_start_hook
should prefix them with ``[USER-DASHBOARD]`` in additionalContext to create
a visible trust boundary in Claude's view.
"""
from pathlib import Path
from datetime import datetime, timezone
import json
import os
import uuid
import tempfile
import threading

# Process-wide lock: serialises concurrent enqueue / mark_fired within one process.
# Cross-process safety uses a lock file alongside the queue file.
_LOCK = threading.Lock()


def queue_path() -> Path:
    """Return the path to the JSONL queue file, creating parent dirs if needed."""
    p = Path.home() / ".claude" / "loadout" / "checkin_queue.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _lock_path(path: Path) -> Path:
    return path.with_suffix(".lock")


def _now_z(dt: datetime) -> str:
    """Format a datetime as UTC ISO 8601 with trailing Z."""
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _read_all(path: Path) -> list[dict]:
    """Read all valid JSONL lines from the queue file."""
    if not path.exists():
        return []
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return entries


def _write_all(path: Path, entries: list[dict]) -> None:
    """Atomically write all entries back to the queue file."""
    dir_ = path.parent
    fd, tmp = tempfile.mkstemp(dir=dir_, prefix=".queue_tmp_", suffix=".jsonl")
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


def _pid_is_alive(pid: int) -> bool:
    """Return True if the process with *pid* is still running, False if dead.

    Cross-platform: uses os.kill(pid, 0) on Unix and tasklist on Windows.
    Returns True on any unexpected error (conservative: assume alive).
    """
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        # Process exists but we lack permission to signal it.
        return True
    except AttributeError:
        # Windows: os.kill behaves differently; fall through to tasklist check.
        pass
    except OSError:
        return True

    # Windows fallback: tasklist (slow, only runs on the stale-lock path).
    import subprocess as _sp
    try:
        result = _sp.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        return str(pid) in result.stdout
    except Exception:
        return True  # Conservative: assume alive on any error.


def _acquire_file_lock(lock_file: Path) -> None:
    """Busy-spin on a lock file for cross-process mutual exclusion.

    The lock file contains the holder's PID as text so a stale-lock check
    can verify whether the holder is still alive before force-removing.
    """
    import time
    deadline = time.monotonic() + 5.0
    max_deadline = time.monotonic() + 30.0
    extended = False
    while True:
        try:
            fd = os.open(str(lock_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, str(os.getpid()).encode())
            finally:
                os.close(fd)
            return
        except FileExistsError:
            if time.monotonic() > deadline:
                # Check if the holder PID is still alive before force-removing.
                try:
                    pid_text = lock_file.read_text(encoding="utf-8").strip()
                    holder_pid = int(pid_text)
                    if _pid_is_alive(holder_pid) and not extended and time.monotonic() < max_deadline:
                        # Holder is alive — extend deadline once by 5s.
                        deadline = time.monotonic() + 5.0
                        extended = True
                        time.sleep(0.005)
                        continue
                except (OSError, ValueError):
                    pass
                # Holder dead or unreadable PID — force-remove stale lock.
                try:
                    lock_file.unlink(missing_ok=True)
                except OSError:
                    pass
                continue
            time.sleep(0.005)


def _release_file_lock(lock_file: Path) -> None:
    try:
        lock_file.unlink(missing_ok=True)
    except OSError:
        pass


def _mutate_queue(path: Path, new_entry: dict | None = None, flip_id: str | None = None) -> dict | None:
    """Thread-safe + file-lock-safe queue mutation.

    Either appends new_entry OR flips fired=True for flip_id.
    Returns new_entry if appending, else None.
    """
    lock_file = _lock_path(path)
    with _LOCK:
        _acquire_file_lock(lock_file)
        try:
            entries = _read_all(path)
            if new_entry is not None:
                entries.append(new_entry)
            if flip_id is not None:
                for e in entries:
                    if e.get("id") == flip_id:
                        e["fired"] = True
            _write_all(path, entries)
        finally:
            _release_file_lock(lock_file)
    return new_entry


def enqueue(kind: str, message: str, scheduled_for: datetime) -> dict:
    """Append a reminder to the queue; return the persisted dict.

    Thread-safe and file-lock-safe atomic write.
    """
    path = queue_path()
    reminder = {
        "id": str(uuid.uuid4()),
        "scheduled_for": _now_z(scheduled_for),
        "kind": kind,
        "message": message,
        "fired": False,
    }
    _mutate_queue(path, new_entry=reminder)
    return reminder


def pending(now: datetime) -> list[dict]:
    """Return entries where scheduled_for <= now AND fired == false."""
    path = queue_path()
    entries = _read_all(path)
    now_z = _now_z(now)
    result = []
    for e in entries:
        if not e.get("fired", False) and e.get("scheduled_for", "") <= now_z:
            result.append(e)
    return result


def mark_fired(reminder_id: str) -> None:
    """Flip fired=true for matching id. Thread-safe atomic write."""
    path = queue_path()
    _mutate_queue(path, flip_id=reminder_id)
