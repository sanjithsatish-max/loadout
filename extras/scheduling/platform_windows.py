"""
extras/scheduling/platform_windows.py — Windows schtasks wrapper for Loadout scheduling.

Each task is registered as a Windows Scheduled Task named ``loadout-<task_id>``.
The task triggers ``python -m extras.scheduling.scheduler --fire <task_id>``
via the Python interpreter that is currently on PATH.

Public API (matches CONTRACT.md §16):
    register(task_id, cron, name) -> None
    unregister(task_id) -> None
    list_tasks() -> list[dict]
"""

from __future__ import annotations

import csv
import io
import subprocess
import sys
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# Cron-to-schtasks translation
# ---------------------------------------------------------------------------

def _cron_to_schtasks(cron: str) -> tuple[str, str, str]:
    """Translate a 5-field cron expression to schtasks /SC, /MO, /ST flags.

    Returns (schedule_type, modifier_flag, start_time) where modifier_flag
    may be an empty string if not applicable.

    Supported translations (v1.5 subset — no ranges/lists):
      * * * * *       -> MINUTE, no /ST needed
      <M> * * * *     -> DAILY  /ST <HH:00> (every day at minute M of midnight hour)
      <M> <H> * * *   -> DAILY  /ST <HH:MM>
      <M> <H> * * <D> -> WEEKLY /D <dow> /ST <HH:MM>
      */N * * * *     -> MINUTE /MO N

    Raises ValueError for expressions we cannot translate.
    """
    parts = cron.strip().split()
    if len(parts) != 5:
        raise ValueError(f"Expected 5-field cron, got: {cron!r}")

    minute, hour, dom, month, dow = parts

    # Every N minutes
    if minute.startswith("*/") and hour == "*" and dom == "*" and month == "*" and dow == "*":
        n = minute[2:]
        return "MINUTE", f"/MO {n}", ""

    # Every minute
    if all(f == "*" for f in [minute, hour, dom, month, dow]):
        return "MINUTE", "/MO 1", ""

    if dom != "*" or month != "*":
        raise ValueError(
            f"v1.5 scheduler does not support day-of-month or month-specific cron on Windows: {cron!r}"
        )

    # Compute /ST HH:MM
    h = "00" if hour == "*" else str(int(hour)).zfill(2)
    m = "00" if minute == "*" else str(int(minute)).zfill(2)
    st = f"{h}:{m}"

    # Weekly on specific day-of-week
    if dow != "*":
        _dow_map = {0: "SUN", 7: "SUN", 1: "MON", 2: "TUE", 3: "WED", 4: "THU", 5: "FRI", 6: "SAT"}
        try:
            dow_abbr = _dow_map[int(dow)]
        except (KeyError, ValueError):
            raise ValueError(f"Unsupported day-of-week value in cron: {dow!r}")
        return "WEEKLY", f"/D {dow_abbr}", st

    # Daily
    return "DAILY", "", st


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _task_name(task_id: str) -> str:
    return f"loadout-{task_id}"


def register(task_id: str, cron: str, name: str) -> None:
    """Register a Windows Scheduled Task for the given task_id.

    Uses ``schtasks /Create`` with the translated schedule flags.
    Raises subprocess.CalledProcessError on schtasks failure.
    """
    sched_type, modifier, start_time = _cron_to_schtasks(cron)

    python_bin = sys.executable or "python"
    # Build the /TR value with proper shell-quoting for paths with spaces (W2 fix).
    import subprocess as _sp
    task_run = _sp.list2cmdline(
        [python_bin, "-m", "extras.scheduling.scheduler", "--fire", task_id]
    )
    task_name = _task_name(task_id)

    cmd = [
        "schtasks", "/Create",
        "/TN", task_name,
        "/TR", task_run,
        "/SC", sched_type,
        "/F",  # force overwrite if exists
    ]
    if modifier:
        # modifier may be "/MO N" or "/D DOW" — split into separate tokens
        cmd.extend(modifier.split())
    if start_time:
        cmd.extend(["/ST", start_time])

    subprocess.run(cmd, check=True, capture_output=True, text=True)


def unregister(task_id: str) -> None:
    """Delete the Windows Scheduled Task for task_id.

    Silently ignores the case where the task no longer exists.
    """
    task_name = _task_name(task_id)
    try:
        subprocess.run(
            ["schtasks", "/Delete", "/TN", task_name, "/F"],
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as e:
        # Task not found is acceptable (idempotent remove)
        if "cannot find" in (e.stderr or "").lower() or "does not exist" in (e.stdout or "").lower():
            return
        raise


def list_tasks() -> list[dict]:
    """Return all Loadout-managed tasks visible to schtasks.

    Queries ``schtasks /Query /FO CSV`` and filters rows whose TaskName
    starts with ``loadout-``.

    Each entry: {id, name, cron_expr, next_fire_iso}
    Note: schtasks does not store the original cron expression, so
    ``cron_expr`` is returned as an empty string and ``next_fire_iso``
    is parsed from the schtasks output.
    """
    try:
        result = subprocess.run(
            ["schtasks", "/Query", "/FO", "CSV", "/V"],
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError:
        return []

    tasks = []
    reader = csv.DictReader(io.StringIO(result.stdout))
    for row in reader:
        task_name = row.get("TaskName", "").strip().lstrip("\\")
        if not task_name.startswith("loadout-"):
            continue
        task_id = task_name[len("loadout-"):]
        # Parse next run time — field name differs by Windows version
        next_run_raw = row.get("Next Run Time", row.get("Next Runtime", "")) or ""
        next_fire_iso: str | None = None
        for fmt in ("%m/%d/%Y %I:%M:%S %p", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S"):
            try:
                dt = datetime.strptime(next_run_raw.strip(), fmt)
                next_fire_iso = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                break
            except ValueError:
                continue
        tasks.append({
            "id": task_id,
            "name": task_name,
            "cron_expr": "",      # not stored by schtasks
            "next_fire_iso": next_fire_iso,
        })
    return tasks
