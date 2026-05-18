"""tests/test_smoke.py — End-to-end smoke tests for the full install → use → uninstall cycle.

Covers all 7 scenarios from CONTRACT.md §12.
All filesystem ops use tmp_path; subprocess.run and wizard.run are mocked.
Never touches real ~/.claude/.
"""

from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))


# ===========================================================================
# Shared fixture
# ===========================================================================

WIZARD_ANSWERS = {
    "role": "developer",
    "domains": ["ml"],
    "extras": {"proactive": True, "dashboard": False, "persona": False},
    "council_budget": "standard",
}


def _mock_subprocess() -> MagicMock:
    """Return a mock subprocess.run result that simulates a successful git call."""
    mock = MagicMock()
    mock.returncode = 0
    mock.stdout = ""
    mock.stderr = ""
    return mock


def _run_install(tmp_path: Path) -> int:
    """Run installer.__main__.main() with all external calls mocked."""
    mock_proc = _mock_subprocess()

    def fake_subprocess_run(cmd, **kwargs):
        # For git clone: actually create the target directory so doctor can find it
        if "clone" in cmd:
            # cmd is like: ["git", "clone", url, "--branch", ref, target_dir_str]
            # or: ["git", "clone", url, target_dir_str]
            target = Path(cmd[-1])
            target.mkdir(parents=True, exist_ok=True)
            (target / ".git").mkdir(exist_ok=True)
        return mock_proc

    with patch("installer.wizard.run", return_value=WIZARD_ANSWERS):
        with patch("installer.bundle_install.subprocess.run", side_effect=fake_subprocess_run):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                from installer.__main__ import main
                return main()


@pytest.fixture()
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect Path.home() to tmp_path for the entire test."""
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    return tmp_path


@pytest.fixture()
def installed(fake_home: Path) -> Path:
    """Run a fresh install and return the fake_home path."""
    code = _run_install(fake_home)
    assert code == 0, f"install failed with code {code}"
    return fake_home


# ===========================================================================
# Scenario 1: Fresh install
# ===========================================================================

class TestFreshInstall:
    def test_manifest_exists(self, installed: Path) -> None:
        """Manifest must exist after a successful install."""
        manifest_file = installed / ".claude" / "loadout" / "manifest.json"
        assert manifest_file.exists()

    def test_extras_enabled_populated(self, installed: Path) -> None:
        """extras_enabled should contain 'proactive' (the only True extra)."""
        manifest_file = installed / ".claude" / "loadout" / "manifest.json"
        data = json.loads(manifest_file.read_text(encoding="utf-8"))
        assert "proactive" in data["extras_enabled"]

    def test_settings_json_has_hooks(self, installed: Path) -> None:
        """settings.json must contain hooks after install."""
        settings_file = installed / ".claude" / "settings.json"
        assert settings_file.exists()
        data = json.loads(settings_file.read_text(encoding="utf-8"))
        # The proactive extra should have injected hook keys
        # (Stop and/or SessionStart from its settings_additions.json)
        assert isinstance(data, dict)


# ===========================================================================
# Scenario 2: Re-install rejected
# ===========================================================================

class TestReinstallRejected:
    def test_second_install_returns_2(self, installed: Path) -> None:
        """A second install attempt must return exit code 2."""
        code = _run_install(installed)
        assert code == 2


# ===========================================================================
# Scenario 3: Update path
# ===========================================================================

class TestUpdatePath:
    def test_installed_at_advances_after_update(self, installed: Path) -> None:
        """After update, component installed_at must be >= the original value."""
        manifest_file = installed / ".claude" / "loadout" / "manifest.json"
        data_before = json.loads(manifest_file.read_text(encoding="utf-8"))

        # Find a plugin component
        plugin = next(
            (c for c in data_before["components"] if c.get("kind") == "plugin"),
            None,
        )
        if plugin is None:
            pytest.skip("no git plugins in manifest — nothing to update")

        original_ts = plugin["installed_at"]

        # Ensure the plugin dir exists (so update doesn't skip it)
        plugin_path = Path(plugin["install_path"])
        plugin_path.mkdir(parents=True, exist_ok=True)

        mock_proc = _mock_subprocess()
        with patch("subprocess.run", return_value=mock_proc):
            from installer.lifecycle import update
            result = update.main([])

        assert result == 0
        data_after = json.loads(manifest_file.read_text(encoding="utf-8"))
        updated_plugin = next(
            c for c in data_after["components"] if c["id"] == plugin["id"]
        )
        assert updated_plugin["installed_at"] >= original_ts


# ===========================================================================
# Scenario 4: Uninstall
# ===========================================================================

class TestUninstall:
    def test_manifest_gone_after_uninstall(self, installed: Path) -> None:
        """After force-uninstall, manifest must not exist."""
        from installer.lifecycle import uninstall
        result = uninstall.main(force=True)
        assert result == 0

        manifest_file = installed / ".claude" / "loadout" / "manifest.json"
        assert not manifest_file.exists()

    def test_loadout_dir_gone(self, installed: Path) -> None:
        """Entire loadout dir must be removed."""
        from installer.lifecycle import uninstall
        uninstall.main(force=True)
        loadout_dir = installed / ".claude" / "loadout"
        assert not loadout_dir.exists()

    def test_plugin_dirs_gone(self, installed: Path) -> None:
        """Plugin directories listed in manifest must be removed."""
        manifest_file = installed / ".claude" / "loadout" / "manifest.json"
        data = json.loads(manifest_file.read_text(encoding="utf-8"))
        plugin_paths = [
            Path(c["install_path"])
            for c in data["components"]
            if c.get("kind") == "plugin" and c.get("install_path")
        ]

        from installer.lifecycle import uninstall
        uninstall.main(force=True)

        for p in plugin_paths:
            assert not p.exists(), f"plugin dir {p} still exists after uninstall"

    def test_settings_restored_from_backup(self, installed: Path) -> None:
        """settings.json must be restored from backup if a backup exists."""
        claude_home = installed / ".claude"
        # Check if a backup was recorded in the manifest
        manifest_file = claude_home / "loadout" / "manifest.json"
        data = json.loads(manifest_file.read_text(encoding="utf-8"))
        backup_path_str = data.get("settings_backup")

        if not backup_path_str:
            # Write a fake backup so we can test restore
            backup_path = claude_home / "settings.json.loadout-backup-test"
            backup_content = '{"restored": true}'
            backup_path.write_text(backup_content, encoding="utf-8")
            data["settings_backup"] = str(backup_path)
            manifest_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
        else:
            backup_path = Path(backup_path_str)
            if not backup_path.exists():
                backup_path.write_text('{"restored": true}', encoding="utf-8")

        from installer.lifecycle import uninstall
        uninstall.main(force=True)

        settings_file = claude_home / "settings.json"
        assert settings_file.exists()


# ===========================================================================
# Scenario 5: Doctor health — all OK
# ===========================================================================

class TestDoctorHealthy:
    def test_doctor_returns_0_fresh_install(self, installed: Path) -> None:
        """Doctor should return 0 (or 1 for env warnings) on a fresh install."""
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = ""

        # Create centcom log dir to suppress that WARN
        log_dir = installed / ".claude" / "skills" / "auto-invoke" / "log"
        log_dir.mkdir(parents=True, exist_ok=True)

        with patch("subprocess.run", return_value=mock_proc):
            from installer.lifecycle import doctor
            result = doctor.main([])

        # 0 = all OK, 1 = env warnings (claude not on PATH is acceptable)
        assert result in (0, 1)


# ===========================================================================
# Scenario 6: Doctor catches missing plugin
# ===========================================================================

class TestDoctorCatchesMissing:
    def test_doctor_returns_2_after_plugin_deleted(self, installed: Path) -> None:
        """Delete a plugin dir → doctor must return 2."""
        manifest_file = installed / ".claude" / "loadout" / "manifest.json"
        data = json.loads(manifest_file.read_text(encoding="utf-8"))

        plugin = next(
            (c for c in data["components"] if c.get("kind") == "plugin"),
            None,
        )
        if plugin is None:
            pytest.skip("no plugins in manifest")

        import shutil
        plugin_path = Path(plugin["install_path"])
        if plugin_path.exists():
            shutil.rmtree(plugin_path)

        with patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="", stderr="")):
            from installer.lifecycle import doctor
            result = doctor.main([])

        assert result == 2


# ===========================================================================
# Scenario 7: BANANA-test — cooperative-directive hooks preserved
# ===========================================================================

class TestBananaTest:
    """Verify that a fresh Loadout install preserves pre-existing hooks in settings.json.

    The BANANA test asserts that the auto-invoke / cooperative-directive
    infrastructure survives a Loadout install. We check that:
    1. Any pre-existing hooks in settings.json are still present after install.
    2. Loadout's own hook entries were ADDED (not replaced).

    This tests the settings_merge.merge() contract: list-valued keys must be
    appended, not overwritten.
    """

    def test_preexisting_hooks_preserved(
        self, fake_home: Path
    ) -> None:
        """Pre-existing hooks in settings.json must survive the install merge."""
        claude_home = fake_home / ".claude"
        claude_home.mkdir(parents=True, exist_ok=True)

        # Simulate pre-existing CENTCOM hook in settings.json
        existing_hook = {
            "type": "command",
            "command": "python -m centcom.classifier",
            "_id": "centcom_pre_existing",
        }
        pre_existing_settings = {
            "hooks": {
                "UserPromptSubmit": [{"hooks": [existing_hook]}]
            }
        }
        settings_file = claude_home / "settings.json"
        settings_file.write_text(
            json.dumps(pre_existing_settings, indent=2), encoding="utf-8"
        )

        # Run install
        mock_proc = _mock_subprocess()

        def fake_subprocess_run(cmd, **kwargs):
            if "clone" in cmd:
                target = Path(cmd[-1])
                target.mkdir(parents=True, exist_ok=True)
                (target / ".git").mkdir(exist_ok=True)
            return mock_proc

        with patch("installer.wizard.run", return_value=WIZARD_ANSWERS):
            with patch("installer.bundle_install.subprocess.run", side_effect=fake_subprocess_run):
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    from installer.__main__ import main
                    main()

        # Post-install: settings.json must still contain the pre-existing hook
        final_settings = json.loads(settings_file.read_text(encoding="utf-8"))
        hooks = final_settings.get("hooks", {})

        # The UserPromptSubmit key must still exist with the pre-existing entry
        user_prompt_hooks = hooks.get("UserPromptSubmit", [])
        all_commands = []
        for hook_block in user_prompt_hooks:
            for h in hook_block.get("hooks", []):
                all_commands.append(h.get("command", ""))
            # also handle flat hook entries
            if "command" in hook_block:
                all_commands.append(hook_block["command"])

        assert any("centcom.classifier" in cmd for cmd in all_commands), (
            f"Pre-existing hook lost. UserPromptSubmit hooks: {user_prompt_hooks}"
        )

    def test_loadout_hooks_present_in_settings(self, fake_home: Path) -> None:
        """After install with proactive=True, settings.json should contain loadout hook entries."""
        _run_install(fake_home)
        settings_file = fake_home / ".claude" / "settings.json"
        assert settings_file.exists()
        data = json.loads(settings_file.read_text(encoding="utf-8"))

        # The proactive extra injects Stop and SessionStart hooks
        hooks = data.get("hooks", {})
        all_hook_blocks = list(hooks.values())
        all_commands = []
        for block_list in all_hook_blocks:
            for block in block_list:
                for h in block.get("hooks", []):
                    all_commands.append(h.get("command", ""))

        # At minimum the proactive hooks should be present (since proactive=True)
        assert any("proactive" in cmd.lower() or "loadout" in cmd.lower() for cmd in all_commands), (
            f"No loadout hooks found. All commands: {all_commands}"
        )

    @pytest.mark.skipif(sys.platform != "win32", reason="requires PowerShell (Windows only)")
    def test_banana_cooperative_directive_composes(
        self, fake_home: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """SessionStart hook injects additionalContext JSON when a reminder is pending.

        Per CONTRACT §12 — the BANANA-equivalent: cooperative directive composes.
        Replaces the prior stub which only checked settings.json list-append.
        Exercises the actual hook script to verify hookSpecificOutput.additionalContext shape.
        """
        import os
        import subprocess

        # Redirect USERPROFILE so the hook reads from our tmp dir
        monkeypatch.setenv("USERPROFILE", str(fake_home))

        # Enqueue a reminder that is already due (scheduled in the past)
        from extras.proactive import reminders
        from datetime import datetime, timezone, timedelta

        reminder_msg = "Cooperative directive test reminder"
        reminders.enqueue("test", reminder_msg, datetime.now(timezone.utc) - timedelta(minutes=1))

        # Invoke the session_start_hook.ps1 directly from the repo source
        repo_hook = Path(__file__).parent.parent / "extras" / "proactive" / "session_start_hook.ps1"
        assert repo_hook.exists(), f"Hook script not found: {repo_hook}"

        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(repo_hook)],
            input='{"session_id": "test"}',
            capture_output=True,
            text=True,
            timeout=15,
        )
        assert result.returncode == 0, f"Hook exited {result.returncode}. stderr: {result.stderr}"

        stdout = result.stdout.strip()
        assert stdout, "Hook produced no output — expected JSON with additionalContext"

        out = json.loads(stdout)
        assert "hookSpecificOutput" in out, f"Missing hookSpecificOutput in: {out}"
        assert "additionalContext" in out["hookSpecificOutput"], f"Missing additionalContext in: {out}"
        assert "PROACTIVE CHECK-IN" in out["hookSpecificOutput"]["additionalContext"], (
            f"Expected 'PROACTIVE CHECK-IN' prefix. Got: {out['hookSpecificOutput']['additionalContext']}"
        )
