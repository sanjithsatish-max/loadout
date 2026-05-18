"""
extras/scheduling/scheduler.py — Main API for Loadout OS scheduling (v1.5).

Public API
----------
add(name, cron, message) -> task_id
remove(task_id) -> None
list_scheduled() -> list[dict]
fire_handler(task_id) -> None

CLI
---
python -m extras.scheduling.scheduler add --name <n> --cron "<expr>" --message "<msg>"
python -m extras.scheduling.scheduler remove --id <task_id>
python -m extras.scheduling.scheduler list
python -m extras.scheduling.scheduler --fire <task_id>   # internal — invoked by OS scheduler

Persistent registry: ~/.claude/loadout/scheduled_tasks.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Platform detection
# ---------------------------------------------------------------------------

def _detect_platform() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "darwin"
    return "linux"


def _get_platform_module(platform: str | None = None):
    """Return the correct platform module for registration/unregistration."""
    plat = platform or _detect_platform()
    if plat == "windows":
        from extras.scheduling import platform_windows as _mod
    elif plat == "darwin":
        from extras.scheduling import platform_macos as _mod
    else:
        from extras.scheduling import platform_linux as _mod
    return _mod, plat


# ---------------------------------------------------------------------------
# Persistent registry
# ---------------------------------------------------------------------------

def _registry_path() -> Path:
    p = Path.home() / ".claude" / "loadout" / "scheduled_tasks.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _registry_load() -> dict:
    path = _registry_path()
    if not path.exists():
        return {"tasks": []}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"tasks": []}


def _registry_save(data: dict) -> None:
    path = _registry_path()
    payload = json.dumps(data, indent=2, ensure_ascii=False)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".sched_tmp_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _registry_load_task(task_id: str) -> dict | None:
    data = _registry_load()
    for task in data.get("tasks", []):
        if task.get("id") == task_id:
            return task
    return None


def _registry_add_task(task: dict) -> None:
    data = _registry_load()
    data.setdefault("tasks", []).append(task)
    _registry_save(data)


def _registry_remove_task(task_id: str) -> None:
    data = _registry_load()
    data["tasks"] = [t for t in data.get("tasks", []) if t.get("id") != task_id]
    _registry_save(data)


# ---------------------------------------------------------------------------
# Cron helpers
# ---------------------------------------------------------------------------

_FIELD_RANGES = {
    0: (0, 59),   # minute
    1: (0, 23),   # hour
    2: (1, 31),   # day-of-month
    3: (1, 12),   # month
    4: (0, 7),    # day-of-week (0 and 7 both = Sunday)
}


def validate_cron(expr: str) -> tuple[str, str, str, str, str]:
    """Parse and validate a 5-field cron expression.

    Supported per-field syntax in v1.5:
    - ``*``       — any value
    - ``N``       — a single integer in the valid range for that field
    - ``*/N``     — step (N must be > 0 and within the field's max)

    Ranges (``N-M``) and lists (``a,b,c``) are rejected in v1.5.

    Returns a 5-tuple of strings (min, hour, dom, month, dow).
    Raises ValueError on any violation.
    """
    parts = expr.strip().split()
    if len(parts) != 5:
        raise ValueError(
            f"Cron expression must have exactly 5 fields, got {len(parts)}: {expr!r}"
        )
    names = ("minute", "hour", "day-of-month", "month", "day-of-week")
    for i, (field, name) in enumerate(zip(parts, names)):
        lo, hi = _FIELD_RANGES[i]
        if field == "*":
            continue
        if "," in field:
            raise ValueError(
                f"Lists are not supported in v1.5 cron (field {name}): {field!r}"
            )
        if "-" in field and not field.startswith("*/"):
            raise ValueError(
                f"Ranges are not supported in v1.5 cron (field {name}): {field!r}"
            )
        if field.startswith("*/"):
            step_str = field[2:]
            try:
                step = int(step_str)
            except ValueError:
                raise ValueError(f"Invalid step in cron field {name}: {field!r}")
            if step <= 0:
                raise ValueError(f"Step must be > 0 in cron field {name}: {field!r}")
            continue
        # single integer
        try:
            val = int(field)
        except ValueError:
            raise ValueError(f"Invalid cron field {name}: {field!r}")
        if not (lo <= val <= hi):
            raise ValueError(
                f"Cron field {name} value {val} out of range [{lo}, {hi}]"
            )
    return tuple(parts)  # type: ignore[return-value]


def next_fire_from_cron(expr: str, now: datetime) -> datetime:
    """Compute the next fire datetime after *now* for the given cron expression.

    Uses the ``croniter`` library (must be installed; see requirements.txt).
    """
    try:
        from croniter import croniter  # type: ignore[import]
    except ImportError as e:
        raise ImportError(
            "croniter is required for next_fire_from_cron. "
            "Install it with: pip install croniter>=2.0.0"
        ) from e
    it = croniter(expr, now)
    return it.get_next(datetime)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def add(name: str, cron: str, message: str, _platform: str | None = None) -> str:
    """Register a recurring reminder. Returns the task_id (UUID string).

    Steps:
    1. Validate the cron expression (raises ValueError on malformed input).
    2. Detect the host platform and pick the correct platform module.
    3. Generate a unique task_id.
    4. Call platform.register(task_id, cron, name).
    5. Persist the task to the registry.
    """
    validate_cron(cron)

    plat_mod, plat_name = _get_platform_module(_platform)
    task_id = str(uuid.uuid4())

    plat_mod.register(task_id, cron, name)

    task: dict[str, Any] = {
        "id": task_id,
        "name": name,
        "cron": cron,
        "message": message,
        "platform": plat_name,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    _registry_add_task(task)
    return task_id


def remove(task_id: str, _platform: str | None = None) -> None:
    """Unregister the task from the OS scheduler and clean up the registry."""
    task = _registry_load_task(task_id)
    if task is None:
        return  # already gone — idempotent

    plat_name = _platform or task.get("platform") or _detect_platform()
    plat_mod, _ = _get_platform_module(plat_name)
    plat_mod.unregister(task_id)
    _registry_remove_task(task_id)


def list_scheduled(_platform: str | None = None) -> list[dict]:
    """Return a list of scheduled tasks with next_fire computed from cron.

    Each entry: {id, name, cron, message, next_fire, platform}
    """
    data = _registry_load()
    now = datetime.now(timezone.utc)
    result = []
    for task in data.get("tasks", []):
        try:
            nf = next_fire_from_cron(task["cron"], now)
            next_fire = nf.strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception:
            next_fire = None
        result.append({
            "id": task["id"],
            "name": task["name"],
            "cron": task["cron"],
            "message": task["message"],
            "next_fire": next_fire,
            "platform": task.get("platform", _detect_platform()),
        })
    return result


def fire_handler(task_id: str) -> None:
    """Entry point invoked by the OS scheduler when a task fires.

    Looks up the task in the registry and enqueues it into the v1
    checkin_queue.jsonl so the SessionStart hook delivers it next session.
    """
    from extras.proactive import reminders as _v1_reminders  # late import — avoids circular

    task = _registry_load_task(task_id)
    if task is None:
        return  # stale invocation — task was removed

    _v1_reminders.enqueue(
        kind=f"scheduled:{task['name']}",
        message=task["message"],
        scheduled_for=datetime.now(timezone.utc),  # already due
    )


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    """CLI entry point for `python -m extras.scheduling.scheduler`."""
    parser = argparse.ArgumentParser(
        prog="extras.scheduling.scheduler",
        description="Loadout OS scheduling — manage recurring reminders.",
    )
    # Internal --fire flag (invoked by OS scheduler)
    parser.add_argument(
        "--fire",
        metavar="TASK_ID",
        help=argparse.SUPPRESS,  # internal use only
    )

    subparsers = parser.add_subparsers(dest="command")

    # add subcommand
    add_parser = subparsers.add_parser("add", help="Register a new scheduled reminder.")
    add_parser.add_argument("--name", required=True, help="Human-readable name for the task.")
    add_parser.add_argument("--cron", required=True, help="5-field cron expression, e.g. '0 9 * * *'.")
    add_parser.add_argument("--message", required=True, help="Reminder message text.")

    # remove subcommand
    remove_parser = subparsers.add_parser("remove", help="Remove a scheduled reminder.")
    remove_parser.add_argument("--id", dest="task_id", required=True, help="Task ID to remove.")

    # list subcommand
    subparsers.add_parser("list", help="List all scheduled reminders.")

    args = parser.parse_args(argv)

    # Internal --fire path (must check before subcommand dispatch)
    if args.fire:
        fire_handler(args.fire)
        return 0

    if args.command == "add":
        try:
            task_id = add(args.name, args.cron, args.message)
            print(f"Scheduled task created: {task_id}")
        except ValueError as e:
            print(f"Error: {e}", file=sys.stderr)
            return 1
        return 0

    if args.command == "remove":
        remove(args.task_id)
        print(f"Task {args.task_id} removed.")
        return 0

    if args.command == "list":
        tasks = list_scheduled()
        if not tasks:
            print("No scheduled tasks.")
        else:
            for t in tasks:
                print(
                    f"[{t['id'][:8]}] {t['name']!r} | cron: {t['cron']} "
                    f"| next: {t['next_fire']} | platform: {t['platform']}"
                )
        return 0

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
