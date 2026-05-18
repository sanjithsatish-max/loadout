"""
extras/scheduling/platform_linux.py — systemd --user timer wrapper for Loadout scheduling.

Each task gets a .timer + .service pair under ~/.config/systemd/user/.
Enabled via ``systemctl --user enable --now loadout-<id>.timer``.

Public API (matches CONTRACT.md §16):
    register(task_id, cron, name) -> None
    unregister(task_id) -> None
    list_tasks() -> list[dict]
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _systemd_dir() -> Path:
    return Path.home() / ".config" / "systemd" / "user"


def _timer_path(task_id: str) -> Path:
    return _systemd_dir() / f"loadout-{task_id}.timer"


def _service_path(task_id: str) -> Path:
    return _systemd_dir() / f"loadout-{task_id}.service"


def _cron_to_on_calendar(cron: str) -> str:
    """Convert a 5-field cron expression to a systemd OnCalendar= expression.

    systemd's OnCalendar format: ``DayOfWeek Year-Month-Day Hour:Minute:Second``
    For v1.5 subset (wildcards and single values only).

    Reference: https://www.freedesktop.org/software/systemd/man/systemd.time.html

    Raises ValueError for unsupported patterns (ranges, lists).
    """
    parts = cron.strip().split()
    if len(parts) != 5:
        raise ValueError(f"Expected 5-field cron, got: {cron!r}")
    minute, hour, dom, month, dow = parts

    for f in [minute, hour, dom, month, dow]:
        if "," in f:
            raise ValueError(f"Lists are not supported in v1.5 cron: {f!r}")
        if "-" in f and not f.startswith("*/"):
            raise ValueError(f"Ranges are not supported in v1.5 cron: {f!r}")

    # Map wildcard to systemd wildcard (*)
    def _val(field: str, is_step: bool = False) -> str:
        if field == "*":
            return "*"
        if field.startswith("*/"):
            return field  # systemd supports */N step syntax
        return field

    # systemd OnCalendar: DayOfWeek Year-Month-Day Hour:Minute:Second
    # We don't constrain Year; Month/Day may be wildcards.
    dow_part = _val(dow)
    month_part = _val(month)
    dom_part = _val(dom)
    hour_part = _val(hour)
    minute_part = _val(minute)

    # Build the expression
    # Format: [DayOfWeek] *-Month-Day Hour:Minute:Second
    # Zero-pad numeric hour/minute values for systemd compatibility
    def _pad(f: str) -> str:
        """Zero-pad a single numeric value; leave wildcards/steps as-is."""
        if f == "*" or f.startswith("*/"):
            return f
        try:
            return str(int(f)).zfill(2)
        except ValueError:
            return f

    date_part = f"*-{month_part}-{_pad(dom_part)}"
    time_part = f"{_pad(hour_part)}:{_pad(minute_part)}:00"

    if dow_part != "*":
        _dow_map = {
            "0": "Sun", "7": "Sun",
            "1": "Mon", "2": "Tue", "3": "Wed",
            "4": "Thu", "5": "Fri", "6": "Sat",
        }
        dow_name = _dow_map.get(dow_part, dow_part)
        return f"{dow_name} {date_part} {time_part}"

    return f"{date_part} {time_part}"


def _quote_exec(path: str) -> str:
    """Quote a path for use in a systemd Exec* line.

    systemd 247+ honours double-quoted tokens in Exec* values.
    Wrap paths that contain spaces so they are not split on whitespace.
    """
    if " " in path:
        return f'"{path}"'
    return path


def _write_service(task_id: str) -> None:
    python_bin = sys.executable or "python3"
    exec_start = f"{_quote_exec(python_bin)} -m extras.scheduling.scheduler --fire {task_id}"
    content = f"""\
[Unit]
Description=Loadout scheduled reminder {task_id}

[Service]
Type=oneshot
ExecStart={exec_start}
"""
    _service_path(task_id).write_text(content, encoding="utf-8")


def _write_timer(task_id: str, cron: str, name: str) -> None:
    on_calendar = _cron_to_on_calendar(cron)
    content = f"""\
[Unit]
Description=Loadout timer: {name} ({task_id})

[Timer]
OnCalendar={on_calendar}
Persistent=true

[Install]
WantedBy=timers.target
"""
    _timer_path(task_id).write_text(content, encoding="utf-8")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def register(task_id: str, cron: str, name: str) -> None:
    """Write timer+service units and enable+start the timer."""
    unit_dir = _systemd_dir()
    unit_dir.mkdir(parents=True, exist_ok=True)

    _write_service(task_id)
    _write_timer(task_id, cron, name)

    subprocess.run(
        ["systemctl", "--user", "daemon-reload"],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["systemctl", "--user", "enable", "--now", f"loadout-{task_id}.timer"],
        check=True,
        capture_output=True,
        text=True,
    )


def unregister(task_id: str) -> None:
    """Disable+stop the timer, remove unit files, reload daemon."""
    timer_name = f"loadout-{task_id}.timer"
    try:
        subprocess.run(
            ["systemctl", "--user", "disable", "--now", timer_name],
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError:
        pass  # may not exist — continue to remove files

    _timer_path(task_id).unlink(missing_ok=True)
    _service_path(task_id).unlink(missing_ok=True)

    try:
        subprocess.run(
            ["systemctl", "--user", "daemon-reload"],
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError:
        pass


def list_tasks() -> list[dict]:
    """Return Loadout-managed timer units by globbing ~/.config/systemd/user/.

    Each entry: {id, name, cron_expr, next_fire_iso}
    """
    unit_dir = _systemd_dir()
    if not unit_dir.exists():
        return []

    tasks = []
    for timer_path in sorted(unit_dir.glob("loadout-*.timer")):
        stem = timer_path.stem  # e.g. "loadout-<uuid>"
        task_id = stem[len("loadout-"):]
        tasks.append({
            "id": task_id,
            "name": timer_path.name,
            "cron_expr": "",       # not stored in unit file
            "next_fire_iso": None,
        })
    return tasks
