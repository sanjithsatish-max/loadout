"""installer/lifecycle/doctor.py — Structured health report for Loadout.

Usage
-----
    python -m installer.lifecycle.doctor [--json]

CONTRACT.md §12: doctor.py contract.

8 checks
--------
1. Manifest present, schema valid, version field present.
2. settings.json present; backup present.
3. Each plugin's install_path exists.
4. Each plugin's .git directory exists + git status clean.
5. Each bundled skill/agent present in claude_home.
6. Hooks registered in settings.json that reference loadout; scripts exist.
7. Centcom log directories exist (warn if absent, not error).
8. Python version >=3.11; `claude` CLI on PATH.

Exit codes
----------
0  All OK.
1  At least one WARN (no errors).
2  At least one ERR.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple


class CheckResult(NamedTuple):
    level: str   # "OK" | "WARN" | "ERR"
    message: str


def _check_manifest(claude_home: Path) -> list[CheckResult]:
    """Check 1: manifest present, schema valid, version field present."""
    results: list[CheckResult] = []
    manifest_file = claude_home / "loadout" / "manifest.json"

    if not manifest_file.exists():
        results.append(CheckResult("ERR", f"Manifest missing: {manifest_file}"))
        return results

    try:
        data = json.loads(manifest_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        results.append(CheckResult("ERR", f"Manifest JSON invalid: {exc}"))
        return results

    version = data.get("loadout_version")
    if not version:
        results.append(CheckResult("ERR", "Manifest missing 'loadout_version' field"))
    else:
        results.append(CheckResult("OK", f"Manifest: {manifest_file} (v{version})"))

    return results


def _check_settings(claude_home: Path, manifest: dict | None) -> list[CheckResult]:
    """Check 2: settings.json present; backup present."""
    results: list[CheckResult] = []
    settings_file = claude_home / "settings.json"

    if not settings_file.exists():
        results.append(CheckResult("WARN", f"settings.json missing: {settings_file}"))
    else:
        # Check if backup is present
        backup_path_str = (manifest or {}).get("settings_backup")
        if backup_path_str and Path(backup_path_str).exists():
            results.append(CheckResult(
                "OK", f"Settings: {settings_file} (backup present)"
            ))
        elif backup_path_str:
            results.append(CheckResult(
                "WARN",
                f"Settings: {settings_file} (backup recorded but missing: {backup_path_str})"
            ))
        else:
            results.append(CheckResult(
                "OK", f"Settings: {settings_file} (no backup — fresh install)"
            ))

    return results


def _check_plugin_paths(manifest: dict) -> list[CheckResult]:
    """Check 3: each plugin's install_path exists."""
    results: list[CheckResult] = []
    for comp in manifest.get("components", []):
        if comp.get("kind") != "plugin":
            continue
        comp_id = comp.get("id", "?")
        path_str = comp.get("install_path", "")
        if not path_str:
            results.append(CheckResult("ERR", f"Plugin: {comp_id} — no install_path recorded"))
            continue
        path = Path(path_str)
        if not path.exists():
            results.append(CheckResult("ERR", f"Plugin: {comp_id} — install_path missing: {path}"))
        else:
            results.append(CheckResult("OK", f"Plugin: {comp_id} — {path} exists"))
    return results


def _check_plugin_git(manifest: dict) -> list[CheckResult]:
    """Check 4: each plugin's .git exists + git status clean."""
    results: list[CheckResult] = []
    for comp in manifest.get("components", []):
        if comp.get("kind") != "plugin":
            continue
        comp_id = comp.get("id", "?")
        path_str = comp.get("install_path", "")
        if not path_str:
            continue
        path = Path(path_str)
        if not path.exists():
            continue  # already reported in check 3

        git_dir = path / ".git"
        if not git_dir.exists():
            results.append(CheckResult("WARN", f"Plugin: {comp_id} — .git directory missing at {path}"))
            continue

        # git status --porcelain: empty output means clean
        result = subprocess.run(
            ["git", "-C", str(path), "status", "--porcelain"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            results.append(CheckResult("WARN", f"Plugin: {comp_id} — git status failed"))
        elif result.stdout.strip():
            results.append(CheckResult(
                "WARN",
                f"Plugin: {comp_id} @ {comp.get('ref', '?')} — working tree dirty"
            ))
        else:
            results.append(CheckResult(
                "OK",
                f"Plugin: {comp_id} ({path} @ {comp.get('ref', '?')}, clean)"
            ))
    return results


def _check_bundled_components(claude_home: Path, manifest: dict) -> list[CheckResult]:
    """Check 5: each bundled skill/agent present in claude_home."""
    results: list[CheckResult] = []
    for comp in manifest.get("components", []):
        kind = comp.get("kind")
        if kind not in ("skill", "agent"):
            continue
        if comp.get("source") != "bundled":
            continue
        comp_id = comp.get("id", "?")
        path_str = comp.get("install_path", "")
        if not path_str:
            results.append(CheckResult("WARN", f"{kind.capitalize()}: {comp_id} — no install_path"))
            continue
        path = Path(path_str)
        if not path.exists():
            results.append(CheckResult(
                "WARN",
                f"{kind.capitalize()}: {comp_id} — not found at {path} "
                "(bundled-copy runs at W5; may be normal on first install)"
            ))
        else:
            results.append(CheckResult("OK", f"{kind.capitalize()}: {comp_id} present"))
    return results


def _check_hooks(claude_home: Path) -> list[CheckResult]:
    """Check 6: hooks in settings.json that reference loadout; scripts exist."""
    results: list[CheckResult] = []
    settings_file = claude_home / "settings.json"

    if not settings_file.exists():
        return results  # reported in check 2

    try:
        settings = json.loads(settings_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return results

    hooks: dict = settings.get("hooks", {})
    loadout_hooks_found = False

    # Regex to extract script file paths from hook command strings
    _script_re = re.compile(r'-File\s+"?([^"\s]+\.(?:ps1|sh))"?|"([^"]+\.(?:ps1|sh))"', re.IGNORECASE)

    for _event, hook_list in hooks.items():
        if not isinstance(hook_list, list):
            continue
        for hook in hook_list:
            cmd = hook.get("command", "") if isinstance(hook, dict) else ""
            if "loadout" in cmd.lower() or "installer.lifecycle" in cmd.lower():
                loadout_hooks_found = True
                # Extract and verify script paths from the command string
                for m in _script_re.finditer(cmd):
                    script_path_str = m.group(1) or m.group(2)
                    if script_path_str:
                        script_path = Path(script_path_str)
                        if not script_path.exists():
                            results.append(CheckResult(
                                "ERR",
                                f"Hooks: script referenced in hook command does not exist: {script_path}"
                            ))
                        else:
                            results.append(CheckResult(
                                "OK",
                                f"Hooks: script exists: {script_path}"
                            ))

    if loadout_hooks_found:
        if not any(r.level == "ERR" and "script referenced" in r.message for r in results):
            results.append(CheckResult("OK", "Hooks: loadout hooks found in settings.json"))
    else:
        results.append(CheckResult(
            "WARN",
            "Hooks: no loadout-specific hooks found in settings.json "
            "(expected if using proactive/centcom extras)"
        ))
    return results


def _check_centcom_logs(claude_home: Path) -> list[CheckResult]:
    """Check 7: centcom log dirs exist (warn if absent, not error)."""
    results: list[CheckResult] = []
    log_dir = claude_home / "skills" / "auto-invoke" / "log"
    if not log_dir.exists():
        results.append(CheckResult(
            "WARN",
            f"Centcom log directory missing: {log_dir}"
        ))
    else:
        results.append(CheckResult("OK", f"Centcom log dir: {log_dir}"))
    return results


def _check_environment() -> list[CheckResult]:
    """Check 8: Python >=3.11; claude CLI on PATH."""
    results: list[CheckResult] = []

    # Python version
    vi = sys.version_info
    if (vi.major, vi.minor) >= (3, 11):
        results.append(CheckResult(
            "OK",
            f"Python: {vi.major}.{vi.minor}.{vi.micro} (>=3.11 required)"
        ))
    else:
        results.append(CheckResult(
            "ERR",
            f"Python: {vi.major}.{vi.minor}.{vi.micro} — Loadout requires Python 3.11+"
        ))

    # claude CLI
    claude_bin = shutil.which("claude")
    if claude_bin:
        results.append(CheckResult("OK", f"claude CLI: found at {claude_bin}"))
    else:
        results.append(CheckResult("WARN", "claude CLI: not found on PATH"))

    return results


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    """Run all health checks and print a structured report.

    Returns
    -------
    int
        0 if all OK, 1 if any warnings (no errors), 2 if any errors.
    """
    from .._console import ensure_utf8_console
    ensure_utf8_console()
    parser = argparse.ArgumentParser(
        prog="python -m installer.lifecycle.doctor",
        description="Loadout health check.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit results as a JSON array instead of human-readable text.",
    )
    args = parser.parse_args(argv)
    emit_json: bool = args.json

    from installer import manifest as manifest_mod

    manifest = manifest_mod.load()
    claude_home_str = (manifest or {}).get("claude_home", "")
    claude_home = Path(claude_home_str) if claude_home_str else Path.home() / ".claude"

    # Run all 8 checks
    results: list[CheckResult] = []
    results += _check_manifest(claude_home)
    results += _check_settings(claude_home, manifest)

    if manifest is not None:
        results += _check_plugin_paths(manifest)
        results += _check_plugin_git(manifest)
        results += _check_bundled_components(claude_home, manifest)
    else:
        results.append(CheckResult(
            "ERR", "Cannot run plugin/component checks — manifest missing."
        ))

    results += _check_hooks(claude_home)
    results += _check_centcom_logs(claude_home)
    results += _check_environment()

    # Count by level
    n_errors = sum(1 for r in results if r.level == "ERR")
    n_warnings = sum(1 for r in results if r.level == "WARN")
    n_ok = sum(1 for r in results if r.level == "OK")

    exit_code = 2 if n_errors > 0 else (1 if n_warnings > 0 else 0)

    if emit_json:
        output = [{"level": r.level, "message": r.message} for r in results]
        output.append({
            "level": "SUMMARY",
            "message": f"{n_errors} errors, {n_warnings} warnings, {n_ok} ok. Exit {exit_code}.",
        })
        print(json.dumps(output, indent=2))
    else:
        for r in results:
            print(f"[{r.level}] {r.message}")
        print(
            f"Summary: {n_errors} error(s), {n_warnings} warning(s), {n_ok} ok. "
            f"Exit {exit_code}."
        )

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
