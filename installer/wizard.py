"""
installer/wizard.py — Interactive 6-question setup wizard for Loadout.

Implements the wizard contract defined in CONTRACT.md §7 and the v1 Wizard
Flow described in the project README §"v1 Wizard Flow".

Prints to stdout for user interaction.  Does NOT mutate settings.json or the
manifest — that is the installer entry point's (W2's) responsibility.

No external dependencies — stdlib only.
Python 3.11+.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_BANNER = """\
╔══════════════════════════════════════╗
║  LOADOUT — Personal Claude Kit v1    ║
╚══════════════════════════════════════╝
"""

_EXTRAS_LABELS: dict[str, str] = {
    "proactive": "Proactive daemon  — scheduled check-ins via Stop hook",
    "dashboard": "Status dashboard  — localhost:8770",
    "persona":   "Persona template  — Claude's consistent voice",
}

_ROLE_MAP: dict[str, str] = {
    "1": "developer",
    "2": "writer",
    "3": "researcher",
    "4": "generalist",
}

_BUDGET_MAP: dict[str, str] = {
    "1": "conservative",
    "2": "standard",
    "3": "aggressive",
}


def _print_step(n: int, total: int, title: str) -> None:
    print(f"\n[ {n}/{total} ] {title}")


def _claude_home() -> Path:
    """Return ~/.claude resolved."""
    return Path.home() / ".claude"


# ---------------------------------------------------------------------------
# Question implementations
# ---------------------------------------------------------------------------

def _check_prereqs() -> None:
    """
    Question 1: Prerequisite check.

    Verifies Python >= 3.11, git, and claude CLI are present.
    Prints a checkmark or cross per item.
    Exits with code 1 if any prerequisite is missing.
    """
    _print_step(1, 6, "Prerequisites")

    failures: list[str] = []

    # Python version
    major, minor = sys.version_info.major, sys.version_info.minor
    py_ok = (major, minor) >= (3, 11)
    py_label = f"Python {major}.{minor}"
    print(f"  {'✓' if py_ok else '✗'} {py_label}", flush=True)
    if not py_ok:
        failures.append(f"Python 3.11+ required (found {major}.{minor})")

    # git
    git_path = shutil.which("git")
    git_ok = git_path is not None
    if git_ok:
        try:
            result = subprocess.run(
                ["git", "--version"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            git_ver = result.stdout.strip().replace("git version ", "git ")
        except Exception:
            git_ver = "git"
        print(f"  ✓ {git_ver}", flush=True)
    else:
        print("  ✗ git  (not found — install git from https://git-scm.com/)", flush=True)
        failures.append("git not found")

    # claude CLI
    claude_path = shutil.which("claude")
    claude_ok = claude_path is not None
    if claude_ok:
        try:
            result = subprocess.run(
                ["claude", "--version"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            claude_ver = result.stdout.strip() or "claude CLI"
        except Exception:
            claude_ver = "claude CLI"
        print(f"  ✓ {claude_ver}", flush=True)
    else:
        print(
            "  ✗ claude CLI  (not found — install via: npm install -g @anthropic-ai/claude-code)",
            flush=True,
        )
        failures.append("claude CLI not found")

    if failures:
        print("\n[!] Cannot continue until all prerequisites are met:", flush=True)
        for f in failures:
            print(f"    • {f}", flush=True)
        sys.exit(1)


def _detect_existing_setup() -> dict:
    """
    Question 2: Detect existing ~/.claude/settings.json.

    Reports what will be merged.  Does NOT mutate anything.
    Returns a dict with detection info for the wizard answers.
    """
    _print_step(2, 6, "Detecting existing setup")

    home = _claude_home()
    settings_file = home / "settings.json"

    detection: dict = {
        "settings_exists": False,
        "hook_count": 0,
    }

    if settings_file.exists():
        detection["settings_exists"] = True
        try:
            data = json.loads(settings_file.read_text(encoding="utf-8"))
            # Count hooks (hooks may live under "hooks" key as a list or dict)
            hooks = data.get("hooks", {})
            if isinstance(hooks, dict):
                count = sum(
                    len(v) if isinstance(v, list) else 1
                    for v in hooks.values()
                )
            elif isinstance(hooks, list):
                count = len(hooks)
            else:
                count = 0
            detection["hook_count"] = count
            print(
                f"  ✓ ~/.claude/settings.json — will merge additively (backup will be created)",
                flush=True,
            )
            print(f"  ✓ {count} hook(s) present, will be preserved", flush=True)
        except (json.JSONDecodeError, OSError):
            print(
                "  ! ~/.claude/settings.json found but unreadable — will treat as empty",
                flush=True,
            )
    else:
        print("  — No existing settings.json found — will create fresh", flush=True)

    return detection


def _ask_role() -> str:
    """
    Question 3: Primary work role.

    Returns one of: 'developer', 'writer', 'researcher', 'generalist'.
    """
    _print_step(3, 6, "What's your primary work?")
    print("  1. Software development     (+ coder, reviewer, orchestrator, adversarial-review)")
    print("  2. Writing / research       (+ researcher, graphify, docx, pdf)")
    print("  3. Research                 (+ researcher, web-safety, graphify)")
    print("  4. Mixed / generalist       (balanced default)")
    print()

    while True:
        raw = input("  Enter 1–4 [4]: ").strip() or "4"
        if raw in _ROLE_MAP:
            role = _ROLE_MAP[raw]
            print(f"  → {role}", flush=True)
            return role
        print("  Please enter a number between 1 and 4.")


def _ask_domains() -> list[str]:
    """
    Question 4: Superbrain domains.

    Returns a list of domain strings (may be empty).
    """
    _print_step(4, 6, "Domains for your Superbrain?")
    print('  Comma-separated, e.g. "ml, design, finance".  Press Enter to skip.')
    print()

    raw = input("  Domains: ").strip()
    if not raw:
        return []
    domains = [d.strip().lower() for d in raw.split(",") if d.strip()]
    print(f"  → {domains}", flush=True)
    return domains


def _ask_extras() -> dict[str, bool]:
    """
    Question 5: Extras to enable.

    Shows each available extra and prompts y/n.
    Returns a dict mapping extra ids to bool.
    """
    _print_step(5, 6, "Extras to enable")
    print("  (Voice wake and webhook bridge are v1.5/v2 — not shown here)")
    print()

    extras: dict[str, bool] = {}
    for key, label in _EXTRAS_LABELS.items():
        while True:
            raw = input(f"  Enable {label}? [Y/n]: ").strip().lower() or "y"
            if raw in ("y", "yes", "n", "no"):
                extras[key] = raw in ("y", "yes")
                break
            print("    Please enter y or n.")

    enabled = [k for k, v in extras.items() if v]
    print(f"  → enabled: {enabled if enabled else 'none'}", flush=True)
    return extras


def _ask_council_budget() -> str:
    """
    Question 6: Council budget cap.

    Returns one of: 'conservative', 'standard', 'aggressive'.
    """
    _print_step(6, 6, "Council budget cap")
    print("  1. Conservative  ($1,  Sonnet advisors)")
    print("  2. Standard      ($5,  mixed)   [recommended]")
    print("  3. Aggressive    ($10, Opus on strategic only)")
    print()

    while True:
        raw = input("  Enter 1–3 [2]: ").strip() or "2"
        if raw in _BUDGET_MAP:
            budget = _BUDGET_MAP[raw]
            print(f"  → {budget}", flush=True)
            return budget
        print("  Please enter 1, 2, or 3.")


# ---------------------------------------------------------------------------
# Public API (CONTRACT.md §7)
# ---------------------------------------------------------------------------

def run() -> dict:
    """
    Run the interactive 6-question Loadout setup wizard.

    Prints to stdout throughout.  Exits with code 1 if prerequisites are not
    met.  Does NOT mutate settings.json or the manifest — the caller
    (installer/__main__.py, W2) wires those together.

    Returns a wizard_answers dict with shape:
    {
        "role": "developer" | "writer" | "researcher" | "generalist",
        "domains": list[str],
        "extras": {"proactive": bool, "dashboard": bool, "persona": bool},
        "council_budget": "conservative" | "standard" | "aggressive",
    }

    CONTRACT.md §7.
    """
    from ._console import ensure_utf8_console
    ensure_utf8_console()
    print(_BANNER, flush=True)

    # Q1 — exits if prereqs fail
    _check_prereqs()

    # Q2 — detection only, no mutation
    _detect_existing_setup()

    # Q3–Q6
    role = _ask_role()
    domains = _ask_domains()
    extras = _ask_extras()
    council_budget = _ask_council_budget()

    print("\n╔══════════════════════════════════════╗")
    print("║  All set! Running install…           ║")
    print("╚══════════════════════════════════════╝\n")

    return {
        "role": role,
        "domains": domains,
        "extras": extras,
        "council_budget": council_budget,
    }


if __name__ == "__main__":
    # Quick manual test — not the production entry point (that's __main__.py, W2).
    answers = run()
    print("\nWizard answers:")
    print(json.dumps(answers, indent=2))
