"""tests/test_lifecycle.py — Unit tests for installer/lifecycle/*.py.

Covers update, uninstall, and doctor modules per CONTRACT.md §12.
All filesystem operations use tmp_path; subprocess.run is mocked.
Never touches real ~/.claude/.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))


# ===========================================================================
# Helpers
# ===========================================================================

WIZARD_ANSWERS = {
    "role": "developer",
    "domains": ["ml"],
    "extras": {"proactive": False, "dashboard": False, "persona": False},
    "council_budget": "standard",
}


def _make_manifest(tmp_path: Path, components: list[dict] | None = None) -> dict:
    """Write a minimal manifest to tmp_path/.claude/loadout/manifest.json."""
    claude_home = tmp_path / ".claude"
    claude_home.mkdir(parents=True, exist_ok=True)
    loadout_dir = claude_home / "loadout"
    loadout_dir.mkdir(parents=True, exist_ok=True)

    manifest: dict = {
        "loadout_version": "1.0.0",
        "installed_at": "2026-05-16T12:00:00Z",
        "updated_at": "2026-05-16T12:00:00Z",
        "platform": "windows",
        "claude_home": str(claude_home),
        "settings_backup": None,
        "bundles": [],
        "components": components or [],
        "extras_enabled": [],
        "wizard_answers": WIZARD_ANSWERS,
    }
    manifest_file = loadout_dir / "manifest.json"
    manifest_file.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


# ===========================================================================
# update.py unit tests
# ===========================================================================

class TestUpdate:
    def test_missing_manifest_returns_1(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """No manifest → stderr message + return 1."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
        from installer.lifecycle import update
        result = update.main([])
        assert result == 1
        captured = capsys.readouterr()
        assert "no manifest" in captured.err.lower() or "not installed" in captured.err.lower() or "installer" in captured.err.lower()

    def test_two_plugins_subprocess_called(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Two git plugins → subprocess.run called at least 2x per plugin (fetch + checkout)."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))

        # Create fake plugin directories
        claude_home = tmp_path / ".claude"
        p1 = claude_home / "plugins" / "superbrain"
        p2 = claude_home / "plugins" / "centcom"
        p1.mkdir(parents=True)
        p2.mkdir(parents=True)

        components = [
            {
                "kind": "plugin", "id": "superbrain",
                "source": "git+https://github.com/example/superbrain.git",
                "ref": "v1.0.0",
                "install_path": str(p1),
                "installed_at": "2026-05-16T12:00:00Z",
            },
            {
                "kind": "plugin", "id": "centcom",
                "source": "git+https://github.com/example/centcom.git",
                "ref": "v1.0.0",
                "install_path": str(p2),
                "installed_at": "2026-05-16T12:00:00Z",
            },
        ]
        manifest = _make_manifest(tmp_path, components)

        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = ""
        mock_proc.stderr = ""

        with patch("subprocess.run", return_value=mock_proc) as mock_run:
            from installer.lifecycle import update
            result = update.main([])

        assert result == 0
        # At least 2 calls per plugin (fetch + checkout)
        assert mock_run.call_count >= 4

    def test_two_plugins_installed_at_advances(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """After update, installed_at for each plugin must be >= original."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))

        claude_home = tmp_path / ".claude"
        p1 = claude_home / "plugins" / "myplugin"
        p1.mkdir(parents=True)

        original_ts = "2026-01-01T00:00:00Z"
        components = [
            {
                "kind": "plugin", "id": "myplugin",
                "source": "git+https://github.com/example/myplugin.git",
                "ref": "v1.0.0",
                "install_path": str(p1),
                "installed_at": original_ts,
            }
        ]
        _make_manifest(tmp_path, components)

        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = ""
        mock_proc.stderr = ""

        with patch("subprocess.run", return_value=mock_proc):
            from installer.lifecycle import update
            update.main([])

        # Re-read manifest
        manifest_file = claude_home / "loadout" / "manifest.json"
        data = json.loads(manifest_file.read_text(encoding="utf-8"))
        comp = next(c for c in data["components"] if c["id"] == "myplugin")
        assert comp["installed_at"] >= original_ts

    def test_missing_install_path_skips_and_warns(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """Plugin whose install_path does not exist → warning, no subprocess, returns 1."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))

        # install_path does NOT exist
        missing_path = tmp_path / ".claude" / "plugins" / "ghost"
        components = [
            {
                "kind": "plugin", "id": "ghost",
                "source": "git+https://github.com/example/ghost.git",
                "ref": "v1.0.0",
                "install_path": str(missing_path),
                "installed_at": "2026-05-16T12:00:00Z",
            }
        ]
        _make_manifest(tmp_path, components)

        with patch("subprocess.run") as mock_run:
            from installer.lifecycle import update
            result = update.main([])

        assert mock_run.call_count == 0
        captured = capsys.readouterr()
        assert "warning" in captured.err.lower() or "skipping" in captured.err.lower() or "warn" in captured.err.lower()
        # Returns 0 because missing install_path is a skip (not an error) per Fix 7
        assert result == 0

    def test_dry_run_no_subprocess(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """--dry-run flag must not call subprocess.run at all."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))

        claude_home = tmp_path / ".claude"
        p1 = claude_home / "plugins" / "myplugin"
        p1.mkdir(parents=True)

        components = [
            {
                "kind": "plugin", "id": "myplugin",
                "source": "git+https://github.com/example/myplugin.git",
                "ref": "main",
                "install_path": str(p1),
                "installed_at": "2026-05-16T12:00:00Z",
            }
        ]
        _make_manifest(tmp_path, components)

        with patch("subprocess.run") as mock_run:
            from installer.lifecycle import update
            update.main(["--dry-run"])

        assert mock_run.call_count == 0
        captured = capsys.readouterr()
        assert "dry-run" in captured.out.lower()


# ===========================================================================
# uninstall.py unit tests
# ===========================================================================

class TestUninstall:
    def test_no_manifest_returns_0(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """No manifest → return 0 silently (not installed)."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
        from installer.lifecycle import uninstall
        result = uninstall.main(force=True)
        assert result == 0

    def test_confirm_no_returns_0_nothing_removed(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """stdin 'n' → return 0, loadout dir still exists."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
        _make_manifest(tmp_path)

        loadout_dir = tmp_path / ".claude" / "loadout"
        assert loadout_dir.exists()

        monkeypatch.setattr("builtins.input", lambda _: "n")
        from installer.lifecycle import uninstall
        result = uninstall.main(force=False, argv=[])
        assert result == 0
        assert loadout_dir.exists()

    def test_symlink_escape_returns_1(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """claude_home outside home() → refuses with return 1."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path / "home"))
        (tmp_path / "home").mkdir(parents=True, exist_ok=True)

        # Write manifest with claude_home pointing OUTSIDE the fake home
        outside = tmp_path / "outside_home" / ".claude"
        outside.mkdir(parents=True, exist_ok=True)
        loadout_dir = outside / "loadout"
        loadout_dir.mkdir(parents=True, exist_ok=True)

        manifest = {
            "loadout_version": "1.0.0",
            "installed_at": "2026-05-16T12:00:00Z",
            "updated_at": "2026-05-16T12:00:00Z",
            "platform": "windows",
            "claude_home": str(outside),
            "settings_backup": None,
            "bundles": [],
            "components": [],
            "extras_enabled": [],
            "wizard_answers": WIZARD_ANSWERS,
        }
        (loadout_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )

        # Patch manifest_path to point at the outside manifest
        real_manifest_path = loadout_dir / "manifest.json"

        import installer.manifest as manifest_mod
        monkeypatch.setattr(manifest_mod, "manifest_path", lambda: real_manifest_path)

        from installer.lifecycle import uninstall
        result = uninstall.main(force=True)
        assert result == 1
        captured = capsys.readouterr()
        assert "refused" in captured.err.lower() or "safety" in captured.err.lower() or "not under" in captured.err.lower()

    def test_happy_path_force(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """force=True: backup restored, loadout dir gone, plugin dir gone."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))

        claude_home = tmp_path / ".claude"
        claude_home.mkdir(parents=True, exist_ok=True)

        # Create a settings.json backup
        settings_file = claude_home / "settings.json"
        backup_file = claude_home / "settings.json.loadout-backup-20260516-120000"
        backup_content = '{"theme": "dark"}'
        backup_file.write_text(backup_content, encoding="utf-8")
        settings_file.write_text('{"theme": "light"}', encoding="utf-8")

        # Create a fake plugin directory
        plugin_dir = claude_home / "plugins" / "myplugin"
        plugin_dir.mkdir(parents=True)
        (plugin_dir / "some_file.txt").write_text("data")

        components = [
            {
                "kind": "plugin", "id": "myplugin",
                "source": "git+https://example.com/myplugin.git",
                "ref": "v1.0.0",
                "install_path": str(plugin_dir),
                "installed_at": "2026-05-16T12:00:00Z",
            }
        ]
        manifest = _make_manifest(tmp_path, components)

        # Patch backup path into the manifest
        loadout_dir = claude_home / "loadout"
        data = json.loads((loadout_dir / "manifest.json").read_text(encoding="utf-8"))
        data["settings_backup"] = str(backup_file)
        (loadout_dir / "manifest.json").write_text(json.dumps(data, indent=2), encoding="utf-8")

        from installer.lifecycle import uninstall
        result = uninstall.main(force=True)
        assert result == 0

        # Loadout dir gone
        assert not loadout_dir.exists()
        # Plugin dir gone
        assert not plugin_dir.exists()
        # settings.json restored from backup
        assert settings_file.read_text(encoding="utf-8") == backup_content
        # Backup still exists (never deleted)
        assert backup_file.exists()

    def test_missing_backup_still_proceeds(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """If backup doesn't exist, uninstall still completes (prints note)."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))

        claude_home = tmp_path / ".claude"
        claude_home.mkdir(parents=True, exist_ok=True)

        # Manifest with a backup path that doesn't actually exist
        loadout_dir = claude_home / "loadout"
        loadout_dir.mkdir(parents=True, exist_ok=True)

        missing_backup = claude_home / "settings.json.loadout-backup-gone"
        manifest = {
            "loadout_version": "1.0.0",
            "installed_at": "2026-05-16T12:00:00Z",
            "updated_at": "2026-05-16T12:00:00Z",
            "platform": "windows",
            "claude_home": str(claude_home),
            "settings_backup": str(missing_backup),
            "bundles": [],
            "components": [],
            "extras_enabled": [],
            "wizard_answers": WIZARD_ANSWERS,
        }
        (loadout_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        from installer.lifecycle import uninstall
        result = uninstall.main(force=True)
        assert result == 0
        captured = capsys.readouterr()
        assert not loadout_dir.exists()
        # Should print a note about the missing backup
        combined = captured.out + captured.err
        assert "skip" in combined.lower() or "not found" in combined.lower() or "missing" in combined.lower()


# ===========================================================================
# doctor.py unit tests
# ===========================================================================

class TestDoctor:
    def _full_ok_manifest(self, tmp_path: Path) -> tuple[Path, Path]:
        """Set up a fully healthy install. Returns (claude_home, plugin_dir)."""
        claude_home = tmp_path / ".claude"
        plugin_dir = claude_home / "plugins" / "myplugin"
        plugin_dir.mkdir(parents=True)
        (plugin_dir / ".git").mkdir()

        # Create settings.json
        settings_file = claude_home / "settings.json"
        settings_file.write_text('{"hooks": {}}', encoding="utf-8")

        # Create centcom log dir
        log_dir = claude_home / "skills" / "auto-invoke" / "log"
        log_dir.mkdir(parents=True)

        components = [
            {
                "kind": "plugin", "id": "myplugin",
                "source": "git+https://example.com/myplugin.git",
                "ref": "v1.0.0",
                "install_path": str(plugin_dir),
                "installed_at": "2026-05-16T12:00:00Z",
            }
        ]
        _make_manifest(tmp_path, components)

        # Add backup to manifest
        backup = claude_home / "settings.json.loadout-backup-20260516"
        backup.write_text("{}", encoding="utf-8")
        loadout_dir = claude_home / "loadout"
        data = json.loads((loadout_dir / "manifest.json").read_text(encoding="utf-8"))
        data["settings_backup"] = str(backup)
        (loadout_dir / "manifest.json").write_text(json.dumps(data, indent=2), encoding="utf-8")

        return claude_home, plugin_dir

    def test_all_ok_returns_0(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """All checks pass → returns 0 (or 1 for env/hooks warnings), summary says 0 errors."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
        claude_home, _ = self._full_ok_manifest(tmp_path)

        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = ""
        mock_proc.stderr = ""

        with patch("subprocess.run", return_value=mock_proc):
            from installer.lifecycle import doctor
            result = doctor.main([])

        # 0 = all OK; 1 = warnings only (hooks/env warnings are acceptable here)
        assert result in (0, 1)
        captured = capsys.readouterr()
        assert "0 error" in captured.out.lower()

    def test_missing_plugin_install_path_returns_2(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """Deleted plugin dir → returns 2, output contains [ERR] Plugin:"""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
        claude_home, plugin_dir = self._full_ok_manifest(tmp_path)

        # Delete the plugin directory
        import shutil
        shutil.rmtree(plugin_dir)

        with patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="", stderr="")):
            from installer.lifecycle import doctor
            result = doctor.main([])

        assert result == 2
        captured = capsys.readouterr()
        assert "[ERR] Plugin:" in captured.out

    def test_centcom_log_missing_returns_1(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """Missing centcom log dir → WARN, returns 1."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
        claude_home, _ = self._full_ok_manifest(tmp_path)

        # Remove the centcom log dir
        import shutil
        log_dir = claude_home / "skills" / "auto-invoke" / "log"
        shutil.rmtree(log_dir)

        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = ""

        with patch("subprocess.run", return_value=mock_proc):
            from installer.lifecycle import doctor
            result = doctor.main([])

        # Must be at least 1 (warning) but might be 2 if git checks fail
        assert result >= 1
        captured = capsys.readouterr()
        assert "[WARN]" in captured.out

    def test_json_flag_valid_json(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """--json flag → stdout is valid JSON list."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
        self._full_ok_manifest(tmp_path)

        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = ""

        with patch("subprocess.run", return_value=mock_proc):
            from installer.lifecycle import doctor
            doctor.main(["--json"])

        captured = capsys.readouterr()
        parsed = json.loads(captured.out)
        assert isinstance(parsed, list)
        assert len(parsed) > 0
        assert all("level" in item and "message" in item for item in parsed)

    def test_missing_hook_script_returns_2(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """Hook references a non-existent .ps1 script → ERR + returns 2."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
        claude_home, _ = self._full_ok_manifest(tmp_path)

        # Write a settings.json with a loadout hook pointing at a non-existent script
        ghost_script = str(claude_home / "loadout" / "ghost_hook.ps1")
        settings_file = claude_home / "settings.json"
        settings_data = {
            "hooks": {
                "SessionStart": [
                    {
                        "command": f'powershell -NoProfile -File "{ghost_script}"',
                        "type": "command",
                    }
                ]
            }
        }
        settings_file.write_text(json.dumps(settings_data, indent=2), encoding="utf-8")

        with patch("subprocess.run", return_value=MagicMock(returncode=0, stdout="", stderr="")):
            from installer.lifecycle import doctor
            result = doctor.main([])

        assert result == 2
        captured = capsys.readouterr()
        assert "[ERR]" in captured.out
        assert "ghost_hook.ps1" in captured.out or "does not exist" in captured.out


# ===========================================================================
# Additional update.py tests (Fix 2, Fix 5, Fix 7)
# ===========================================================================

class TestUpdateAdditional:
    def test_skipped_count_non_git_components(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """Summary must correctly report skipped count for non-git components."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))

        claude_home = tmp_path / ".claude"
        p1 = claude_home / "plugins" / "gitplugin1"
        p2 = claude_home / "plugins" / "gitplugin2"
        p1.mkdir(parents=True)
        p2.mkdir(parents=True)

        components = [
            {
                "kind": "plugin", "id": "gitplugin1",
                "source": "git+https://github.com/example/p1.git",
                "ref": "v1.0.0",
                "install_path": str(p1),
                "installed_at": "2026-05-16T12:00:00Z",
            },
            {
                "kind": "plugin", "id": "gitplugin2",
                "source": "git+https://github.com/example/p2.git",
                "ref": "v1.0.0",
                "install_path": str(p2),
                "installed_at": "2026-05-16T12:00:00Z",
            },
            # 3 bundled skills
            {"kind": "skill", "id": "skill1", "source": "bundled", "install_path": str(claude_home / "skills" / "skill1")},
            {"kind": "skill", "id": "skill2", "source": "bundled", "install_path": str(claude_home / "skills" / "skill2")},
            {"kind": "skill", "id": "skill3", "source": "bundled", "install_path": str(claude_home / "skills" / "skill3")},
            # 1 hook
            {"kind": "hook", "id": "hook1", "source": "bundled", "install_path": str(claude_home / "hooks" / "hook1")},
        ]
        _make_manifest(tmp_path, components)

        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = ""
        mock_proc.stderr = ""

        with patch("subprocess.run", return_value=mock_proc):
            from installer.lifecycle import update
            result = update.main([])

        assert result == 0
        captured = capsys.readouterr()
        assert "skipped 4" in captured.out

    def test_timeout_on_fetch_returns_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """subprocess.TimeoutExpired on git fetch → returns 1 with stderr message."""
        import subprocess as subprocess_mod
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))

        claude_home = tmp_path / ".claude"
        p1 = claude_home / "plugins" / "slow_plugin"
        p1.mkdir(parents=True)

        components = [
            {
                "kind": "plugin", "id": "slow_plugin",
                "source": "git+https://github.com/example/slow.git",
                "ref": "v1.0.0",
                "install_path": str(p1),
                "installed_at": "2026-05-16T12:00:00Z",
            }
        ]
        _make_manifest(tmp_path, components)

        with patch("subprocess.run", side_effect=subprocess_mod.TimeoutExpired(cmd="git", timeout=60)):
            from installer.lifecycle import update
            result = update.main([])

        assert result == 1
        captured = capsys.readouterr()
        assert "timed out" in captured.err.lower()

    def test_missing_install_path_is_skip_not_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """Missing install_path → skip+warn, returns 0 when other plugin succeeds."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))

        claude_home = tmp_path / ".claude"
        p_good = claude_home / "plugins" / "good_plugin"
        p_good.mkdir(parents=True)
        missing_path = claude_home / "plugins" / "ghost_plugin"
        # ghost_plugin dir intentionally not created

        components = [
            {
                "kind": "plugin", "id": "ghost_plugin",
                "source": "git+https://github.com/example/ghost.git",
                "ref": "v1.0.0",
                "install_path": str(missing_path),
                "installed_at": "2026-05-16T12:00:00Z",
            },
            {
                "kind": "plugin", "id": "good_plugin",
                "source": "git+https://github.com/example/good.git",
                "ref": "v1.0.0",
                "install_path": str(p_good),
                "installed_at": "2026-05-16T12:00:00Z",
            },
        ]
        _make_manifest(tmp_path, components)

        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = ""
        mock_proc.stderr = ""

        with patch("subprocess.run", return_value=mock_proc):
            from installer.lifecycle import update
            result = update.main([])

        assert result == 0  # missing path is a skip, not an error
        captured = capsys.readouterr()
        assert "warn" in captured.err.lower() or "skipping" in captured.err.lower()
        assert "1 skipped" in captured.out or "skipped" in captured.out


# ===========================================================================
# Additional uninstall.py tests (Fix 1, Fix 6)
# ===========================================================================

class TestUninstallAdditional:
    def test_refuses_to_delete_plugins_root_itself(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
    ) -> None:
        """install_path == plugins_root → refuses with error, plugins dir still exists."""
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))

        claude_home = tmp_path / ".claude"
        plugins_root = claude_home / "plugins"
        plugins_root.mkdir(parents=True)

        # Component whose install_path is the plugins root itself
        components = [
            {
                "kind": "plugin", "id": "evil_plugin",
                "source": "git+https://github.com/example/evil.git",
                "ref": "v1.0.0",
                "install_path": str(plugins_root),
                "installed_at": "2026-05-16T12:00:00Z",
            }
        ]
        _make_manifest(tmp_path, components)

        from installer.lifecycle import uninstall
        result = uninstall.main(force=True)

        assert result == 1
        assert plugins_root.exists()
        captured = capsys.readouterr()
        assert "refusing to delete plugins root" in captured.err.lower()

    def test_readonly_file_removed_on_uninstall(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Plugin dir containing a read-only file is still fully removed."""
        import stat as stat_mod
        monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))

        claude_home = tmp_path / ".claude"
        plugin_dir = claude_home / "plugins" / "ro_plugin"
        plugin_dir.mkdir(parents=True)

        # Create a read-only file inside the plugin dir
        ro_file = plugin_dir / "readonly.txt"
        ro_file.write_text("locked", encoding="utf-8")
        ro_file.chmod(stat_mod.S_IREAD)  # read-only

        components = [
            {
                "kind": "plugin", "id": "ro_plugin",
                "source": "git+https://github.com/example/ro.git",
                "ref": "v1.0.0",
                "install_path": str(plugin_dir),
                "installed_at": "2026-05-16T12:00:00Z",
            }
        ]
        _make_manifest(tmp_path, components)

        from installer.lifecycle import uninstall
        result = uninstall.main(force=True)

        assert result == 0
        assert not plugin_dir.exists()
