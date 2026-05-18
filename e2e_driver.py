"""
End-to-end package smoke driver (one-shot — not a pytest).

Exercises the real installer/lifecycle modules against a tmp claude_home.
Only subprocess.run is mocked (so git clone doesn't hit the network).
Everything else — wizard answers, manifest writes, settings merge, bundle
install, lifecycle commands — runs the production code paths.

Prints what an actual install + doctor + uninstall + doctor cycle would
look like to a real user.
"""
from __future__ import annotations

import os
import sys
import json
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock


def fake_subprocess_run(args, **kwargs):
    """Mock subprocess.run for git: pretend clone/fetch/checkout all succeed,
    and create the destination directory so doctor can find it."""
    if not isinstance(args, (list, tuple)):
        return MagicMock(returncode=0, stdout="", stderr="")
    cmd = list(args)
    # Handle git clone — create the destination directory
    if "clone" in cmd:
        # git clone <opts> <url> <dest>
        dest = Path(cmd[-1])
        dest.mkdir(parents=True, exist_ok=True)
        (dest / ".git").mkdir(exist_ok=True)
        (dest / "README.md").write_text("# mocked plugin\n", encoding="utf-8")
        return MagicMock(returncode=0, stdout="", stderr="")
    # git status, fetch, checkout, pull — all succeed cleanly
    return MagicMock(returncode=0, stdout="", stderr="")


def fake_wizard_run():
    """Stubbed wizard answers — no real prompts."""
    return {
        "role": "developer",
        "domains": ["ml", "design", "personal-ai"],
        "extras": {"proactive": True, "dashboard": True, "persona": True},
        "council_budget": "standard",
    }


def section(title):
    line = "=" * 70
    print(f"\n{line}\n  {title}\n{line}")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="loadout_e2e_"))
    print(f"E2E sandbox: {tmp}")

    # Make sure the real ~/.claude is NOT touched
    fake_home = tmp / "home"
    fake_home.mkdir()

    real_home = Path.home

    def patched_home():
        return fake_home

    # --- Patch the entire system into the sandbox ---
    patches = [
        patch.object(Path, "home", staticmethod(patched_home)),
        patch("subprocess.run", side_effect=fake_subprocess_run),
        patch("installer.wizard.run", side_effect=fake_wizard_run),
    ]
    for p in patches:
        p.start()

    try:
        section("INSTALL — running installer/__main__.py.main()")
        # Reload so any cached Path.home() calls re-resolve
        from installer import __main__ as main_mod
        rc = main_mod.main()
        print(f"\ninstaller returned: {rc}")

        section("POST-INSTALL — manifest contents")
        manifest_path = fake_home / ".claude" / "loadout" / "manifest.json"
        if manifest_path.exists():
            data = json.loads(manifest_path.read_text())
            # Strip volatile fields for readable output
            interesting = {
                "loadout_version": data.get("loadout_version"),
                "platform": data.get("platform"),
                "bundles": [b["id"] for b in data.get("bundles", [])],
                "extras_enabled": data.get("extras_enabled"),
                "components_count": len(data.get("components", [])),
                "wizard_role": data.get("wizard_answers", {}).get("role"),
                "settings_backup_exists": bool(data.get("settings_backup")),
            }
            print(json.dumps(interesting, indent=2))
        else:
            print(f"NO MANIFEST at {manifest_path}")

        section("POST-INSTALL — settings.json hooks installed")
        settings_path = fake_home / ".claude" / "settings.json"
        if settings_path.exists():
            s = json.loads(settings_path.read_text())
            hooks = s.get("hooks", {})
            for k, v in hooks.items():
                print(f"  {k}: {len(v)} entry/entries")
                for entry in v:
                    for h in entry.get("hooks", []):
                        cmd = h.get("command", "")
                        # Confirm placeholder resolved
                        has_placeholder = "{{LOADOUT_CLAUDE_HOME}}" in cmd
                        print(f"    command: {cmd[:80]}{'...' if len(cmd) > 80 else ''}")
                        print(f"    placeholder unresolved? {has_placeholder}")
        else:
            print("NO settings.json")

        section("POST-INSTALL — persona template exists?")
        persona = fake_home / ".claude" / "loadout" / "persona" / "CLAUDE.md.template"
        print(f"persona template at {persona}: exists={persona.exists()}")
        if persona.exists():
            preview = persona.read_text()[:200]
            print(f"preview:\n{preview}")

        section("DOCTOR — fresh-install health check")
        from installer.lifecycle import doctor
        dc = doctor.main()
        print(f"\ndoctor returned: {dc}")

        section("RE-INSTALL — should refuse with exit code 2")
        rc2 = main_mod.main()
        print(f"second install returned: {rc2} (expected: 2)")

        section("UNINSTALL — force=True")
        from installer.lifecycle import uninstall
        uc = uninstall.main(force=True)
        print(f"\nuninstall returned: {uc}")

        section("POST-UNINSTALL — verify clean state")
        print(f"manifest still present? {manifest_path.exists()} (expected: False)")
        print(f"loadout dir still present? {(fake_home / '.claude' / 'loadout').exists()} (expected: False)")
        print(f"settings backup preserved? {any((fake_home / '.claude').glob('settings.json.loadout-backup-*'))} (expected: True if a backup existed)")

        section("DOCTOR — post-uninstall (expect not-installed)")
        dc2 = doctor.main()
        print(f"\ndoctor returned: {dc2}")

        section("RESULT")
        ok = (
            rc == 0
            and dc in (0, 1)  # 1 acceptable: centcom log dirs missing on fresh tmp
            and rc2 == 2
            and uc == 0
            and not manifest_path.exists()
        )
        print(f"E2E PASS: {ok}")
        return 0 if ok else 1

    finally:
        for p in patches:
            p.stop()
        # Clean up tmp
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
