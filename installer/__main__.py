"""installer/__main__.py — Loadout installer entry point (Weekend 2).

This module wires W1 (wizard, manifest, settings_merge) and W2 (bundle_install)
together into the one-command installer flow described in CONTRACT.md.

Usage:
    python -m installer

Flow:
    1. wizard.run()            — Collect user answers (role, domains, extras, budget).
    2. settings_merge.backup() — Snapshot existing settings.json before any mutation.
    3. manifest_mod.init()     — Create fresh manifest on disk.
    4. install_bundle("core")  — Always install the core bundle.
    5. install_bundle(role)    — Install the role-specific bundle chosen by the wizard.
    6. manifest_mod.save()     — Atomic write of the final manifest.
    7. Print success message.

The installer must be run from the repo root or installed as a package so that
the relative imports resolve correctly.

Contract reference: CONTRACT.md §3, §4, §6, §7.
"""

from __future__ import annotations

import platform
import sys
from pathlib import Path

from . import manifest as manifest_mod
from . import settings_merge
from . import bundle_install
from . import wizard
from ._console import ensure_utf8_console


def main() -> int:
    """Run the full Loadout installation flow.

    Returns
    -------
    int
        Exit code: 0 on success, 1 on failure.
    """
    ensure_utf8_console()
    print("=== Loadout Installer v1 ===")
    print("This will install your personal-AI setup into ~/.claude.\n")

    # Step 1: Run the interactive wizard to collect user preferences.
    try:
        answers = wizard.run()
    except KeyboardInterrupt:
        print("\n[loadout] Installation cancelled by user.", file=sys.stderr)
        return 1

    # Step 2: Resolve ~/.claude and check for existing install.
    claude_home = Path.home() / ".claude"
    claude_home.mkdir(parents=True, exist_ok=True)

    existing = manifest_mod.load()
    if existing is not None:
        manifest_path = manifest_mod.manifest_path()
        print(
            f"Loadout already installed at {manifest_path}.\n"
            "Run scripts/update.* to upgrade or scripts/uninstall.* to remove.",
            file=sys.stderr,
        )
        return 2

    backup_path = settings_merge.backup(claude_home)
    if backup_path:
        print(f"\n[loadout] settings.json backed up -> {backup_path}")
    else:
        print("\n[loadout] No existing settings.json found — starting fresh.")

    # Step 3: Detect platform string per CONTRACT.md §2.
    raw_platform = sys.platform  # e.g. "win32", "darwin", "linux"
    if raw_platform.startswith("win"):
        detected_platform = "windows"
    elif raw_platform == "darwin":
        detected_platform = "darwin"
    else:
        detected_platform = "linux"

    # Step 4: Initialise a fresh manifest (persists to disk via manifest_mod.init).
    m = manifest_mod.init(
        platform=detected_platform,
        claude_home=claude_home,
        settings_backup=backup_path,
        wizard_answers=answers,
    )
    # Populate extras_enabled from wizard answers (CONTRACT.md §2).
    m["extras_enabled"] = [k for k, v in answers.get("extras", {}).items() if v]
    print("[loadout] Manifest initialised.")

    # Step 5: Install the core bundle (always).
    print("\n[loadout] Installing core bundle…")
    try:
        m = bundle_install.install_bundle("core", claude_home, m)
    except Exception as exc:
        print(f"[loadout] ERROR installing core bundle: {exc}", file=sys.stderr)
        manifest_mod.save(m)   # Persist partial state for recovery.
        return 1

    # Step 6: Install the role bundle chosen by the wizard.
    role: str = answers.get("role", "generalist")
    print(f"\n[loadout] Installing role bundle: {role!r}…")
    try:
        m = bundle_install.install_bundle(role, claude_home, m)
    except FileNotFoundError as exc:
        print(
            f"[loadout] ERROR: role bundle {role!r} not found: {exc}",
            file=sys.stderr,
        )
        manifest_mod.save(m)
        return 1
    except Exception as exc:
        print(f"[loadout] ERROR installing role bundle {role!r}: {exc}", file=sys.stderr)
        manifest_mod.save(m)
        return 1

    # Step 7: Install settings_additions.json for enabled extras.
    extras_enabled = [k for k, v in answers.get("extras", {}).items() if v]
    repo_root = bundle_install._repo_root()
    for extra_id in extras_enabled:
        additions_path = repo_root / "extras" / extra_id / "settings_additions.json"
        if additions_path.exists():
            print(f"\n[loadout] Installing settings additions for extra: {extra_id!r}…")
            try:
                m = bundle_install.install_settings_additions(
                    additions_path, claude_home, m
                )
            except Exception as exc:
                print(
                    f"[loadout] WARNING: could not install settings additions for "
                    f"{extra_id!r}: {exc}",
                    file=sys.stderr,
                )

    # Step 7b: Persona generator — only if the user enabled it and stdin is a TTY.
    # In non-interactive contexts (E2E driver, automated install), skip the dialog
    # and emit a minimal default template so extras_enabled stays honest.
    if answers.get("extras", {}).get("persona"):
        import os as _os
        _default_persona = {
            "name": _os.environ.get("USER") or _os.environ.get("USERNAME") or "friend",
            "tone": "standard",
            "non_negotiables": [],
        }
        try:
            from extras.persona import generator as _persona_gen
            print("\n[loadout] Generating persona template…")
            try:
                # Try the interactive dialog. If stdin is closed/non-interactive,
                # input() raises EOFError and we fall through to defaults.
                persona_answers = _persona_gen.run_dialog()
            except (EOFError, KeyboardInterrupt):
                print("[loadout] Non-interactive context — using default persona.")
                persona_answers = _default_persona
            template_body = _persona_gen.generate(answers, persona_answers)
            template_path = _persona_gen.write_template(template_body, claude_home)
            print(f"[loadout] Persona template written to: {template_path}")
            print("[loadout] To activate it: copy its contents into ~/.claude/CLAUDE.md")
        except Exception as exc:
            print(
                f"[loadout] WARNING: persona generation failed: {exc}",
                file=sys.stderr,
            )

    # Step 8: Atomic save of the final manifest.
    manifest_mod.save(m)
    print("\n[loadout] Manifest saved.")

    installed_count = len(m.get("components", []))
    print(
        f"\n✓ Loadout installed. "
        f"{installed_count} component(s) recorded. "
        "Open Claude Code to verify."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
