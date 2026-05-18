"""
extras/scheduling/platform_macos.py — launchctl + plist wrapper for Loadout scheduling.

Each task gets a plist at ~/Library/LaunchAgents/com.loadout.<task_id>.plist,
loaded with ``launchctl load -w <path>``.

Public API (matches CONTRACT.md §16):
    register(task_id, cron, name) -> None
    unregister(task_id) -> None
    list_tasks() -> list[dict]
"""

from __future__ import annotations

import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path


# ---------------------------------------------------------------------------
# Plist helpers
# ---------------------------------------------------------------------------

def _plist_path(task_id: str) -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"com.loadout.{task_id}.plist"


def _cron_to_calendar_interval(cron: str) -> dict:
    """Convert a 5-field cron expression to a launchd StartCalendarInterval dict.

    Only non-wildcard fields are included (omitted = any).
    Raises ValueError for unsupported patterns (ranges, lists, step-only).
    """
    parts = cron.strip().split()
    if len(parts) != 5:
        raise ValueError(f"Expected 5-field cron, got: {cron!r}")
    minute, hour, dom, month, dow = parts

    interval: dict = {}

    def _parse(field: str, key: str, lo: int, hi: int) -> None:
        if field == "*":
            return
        if "," in field or "-" in field:
            raise ValueError(f"Lists/ranges not supported in v1.5 cron field {key!r}: {field!r}")
        if field.startswith("*/"):
            raise ValueError(
                f"Step-only cron (*/N) cannot be expressed as StartCalendarInterval on macOS: {field!r}"
            )
        val = int(field)
        if not (lo <= val <= hi):
            raise ValueError(f"Cron field {key} value {val} out of range [{lo}, {hi}]")
        interval[key] = val

    _parse(minute, "Minute", 0, 59)
    _parse(hour, "Hour", 0, 23)
    _parse(dom, "Day", 1, 31)
    _parse(month, "Month", 1, 12)
    _parse(dow, "Weekday", 0, 7)
    return interval


def _build_plist(task_id: str, cron: str, label: str) -> str:
    """Return a plist XML string for the given task."""
    python_bin = sys.executable or "python3"
    calendar_interval = _cron_to_calendar_interval(cron)

    root = ET.Element("plist", version="1.0")
    d = ET.SubElement(root, "dict")

    def add_kv(key: str, value_tag: str, value: str) -> None:
        ET.SubElement(d, "key").text = key
        ET.SubElement(d, value_tag).text = value

    def add_array_kv(key: str, items: list[str]) -> None:
        ET.SubElement(d, "key").text = key
        arr = ET.SubElement(d, "array")
        for item in items:
            ET.SubElement(arr, "string").text = item

    add_kv("Label", "string", f"com.loadout.{task_id}")
    add_array_kv("ProgramArguments", [
        python_bin,
        "-m", "extras.scheduling.scheduler",
        "--fire", task_id,
    ])
    add_kv("RunAtLoad", "false", "")

    # StartCalendarInterval
    ET.SubElement(d, "key").text = "StartCalendarInterval"
    ci_dict = ET.SubElement(d, "dict")
    for k, v in calendar_interval.items():
        ET.SubElement(ci_dict, "key").text = k
        ET.SubElement(ci_dict, "integer").text = str(v)

    add_kv("StandardOutPath", "string", str(Path.home() / ".claude" / "loadout" / f"sched-{task_id}.log"))
    add_kv("StandardErrorPath", "string", str(Path.home() / ".claude" / "loadout" / f"sched-{task_id}.err"))

    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def register(task_id: str, cron: str, name: str) -> None:
    """Write the plist and load it with launchctl."""
    plist_path = _plist_path(task_id)
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    plist_content = _build_plist(task_id, cron, name)
    plist_path.write_text(plist_content, encoding="utf-8")

    subprocess.run(
        ["launchctl", "load", "-w", str(plist_path)],
        check=True,
        capture_output=True,
        text=True,
    )


def unregister(task_id: str) -> None:
    """Unload the launchd job and remove the plist file."""
    plist_path = _plist_path(task_id)
    if plist_path.exists():
        try:
            subprocess.run(
                ["launchctl", "unload", "-w", str(plist_path)],
                check=True,
                capture_output=True,
                text=True,
            )
        except subprocess.CalledProcessError:
            pass  # may already be unloaded — continue to remove file
        plist_path.unlink(missing_ok=True)


def list_tasks() -> list[dict]:
    """Return all Loadout-managed launchd jobs by globbing LaunchAgents.

    Parses each ``com.loadout.*.plist`` file for metadata.
    Each entry: {id, name, cron_expr, next_fire_iso}
    """
    agents_dir = Path.home() / "Library" / "LaunchAgents"
    if not agents_dir.exists():
        return []

    tasks = []
    for plist_path in sorted(agents_dir.glob("com.loadout.*.plist")):
        stem = plist_path.stem  # e.g. "com.loadout.<uuid>"
        task_id = stem[len("com.loadout."):]
        tasks.append({
            "id": task_id,
            "name": plist_path.name,
            "cron_expr": "",       # not stored in plist (StartCalendarInterval used instead)
            "next_fire_iso": None, # launchctl does not expose next-fire easily
        })
    return tasks
