"""
tests/test_settings_merge.py — Pytest suite for installer/settings_merge.py.

Covers:
  - Merge into empty file (no prior settings.json).
  - Merge into existing file (preserves user values).
  - Idempotence (run merge twice → file identical on second pass).
  - Backup created with correct naming pattern.
  - List dedupe (running merge twice doesn't double hooks).

Uses tmp_path fixture throughout; never touches ~/.claude/.
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Make installer package importable without installing.
# ---------------------------------------------------------------------------

sys.path.insert(0, str(Path(__file__).parent.parent))

from installer import settings_merge as sm


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def claude_home(tmp_path: Path) -> Path:
    """Return a tmp directory standing in for ~/.claude."""
    home = tmp_path / ".claude"
    home.mkdir()
    return home


@pytest.fixture()
def sample_additions() -> dict:
    return {
        "hooks": {
            "UserPromptSubmit": [
                {"matcher": ".*", "hooks": [{"type": "command", "command": "echo hello"}]}
            ]
        },
        "model": "claude-sonnet-4-6",
        "permissions": {
            "allow": ["Bash(git *)"],
        },
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _write_settings(claude_home: Path, data: dict) -> None:
    path = sm.settings_path(claude_home)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _read_settings(claude_home: Path) -> dict:
    path = sm.settings_path(claude_home)
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Tests: settings_path
# ---------------------------------------------------------------------------

class TestSettingsPath:
    def test_returns_settings_json(self, claude_home: Path) -> None:
        path = sm.settings_path(claude_home)
        assert path.name == "settings.json"
        assert path.parent == claude_home


# ---------------------------------------------------------------------------
# Tests: backup
# ---------------------------------------------------------------------------

class TestBackup:
    def test_returns_none_when_no_settings(self, claude_home: Path) -> None:
        result = sm.backup(claude_home)
        assert result is None

    def test_returns_backup_path_when_settings_exists(self, claude_home: Path) -> None:
        _write_settings(claude_home, {"model": "claude-sonnet-4-6"})
        result = sm.backup(claude_home)
        assert result is not None
        assert result.exists()

    def test_backup_filename_pattern(self, claude_home: Path) -> None:
        """Backup must match settings.json.loadout-backup-<yyyymmdd-HHMMSS>-<pid>."""
        _write_settings(claude_home, {"model": "claude-sonnet-4-6"})
        result = sm.backup(claude_home)
        assert result is not None
        pattern = re.compile(
            r"settings\.json\.loadout-backup-\d{8}-\d{6}-\d+$"
        )
        assert pattern.search(result.name), f"Unexpected filename: {result.name}"

    def test_backup_filename_pid_suffix(self, claude_home: Path) -> None:
        """Backup filename must end with the process PID."""
        import os as _os
        _write_settings(claude_home, {"model": "claude-sonnet-4-6"})
        result = sm.backup(claude_home)
        assert result is not None
        assert result.name.endswith(f"-{_os.getpid()}")

    def test_backup_preserves_content(self, claude_home: Path) -> None:
        original = {"model": "claude-opus-4-7", "theme": "dark"}
        _write_settings(claude_home, original)
        backup_path = sm.backup(claude_home)
        assert backup_path is not None
        content = json.loads(backup_path.read_text(encoding="utf-8"))
        assert content == original

    def test_two_backups_have_different_names(self, claude_home: Path) -> None:
        """Even with a 1-second sleep, two backup calls produce different timestamps."""
        _write_settings(claude_home, {"x": 1})
        b1 = sm.backup(claude_home)
        time.sleep(1.1)
        b2 = sm.backup(claude_home)
        assert b1 != b2


# ---------------------------------------------------------------------------
# Tests: merge — into empty / missing file
# ---------------------------------------------------------------------------

class TestMergeIntoEmpty:
    def test_creates_settings_when_missing(
        self, claude_home: Path, sample_additions: dict
    ) -> None:
        assert not sm.settings_path(claude_home).exists()
        result = sm.merge(claude_home, sample_additions)
        assert sm.settings_path(claude_home).exists()
        assert result["model"] == "claude-sonnet-4-6"

    def test_merge_into_empty_copies_all_keys(
        self, claude_home: Path, sample_additions: dict
    ) -> None:
        result = sm.merge(claude_home, sample_additions)
        assert "hooks" in result
        assert "model" in result
        assert "permissions" in result

    def test_written_file_is_valid_json(
        self, claude_home: Path, sample_additions: dict
    ) -> None:
        sm.merge(claude_home, sample_additions)
        raw = sm.settings_path(claude_home).read_text(encoding="utf-8")
        parsed = json.loads(raw)  # must not raise
        assert isinstance(parsed, dict)

    def test_written_file_uses_indent_2(
        self, claude_home: Path, sample_additions: dict
    ) -> None:
        sm.merge(claude_home, sample_additions)
        raw = sm.settings_path(claude_home).read_text(encoding="utf-8")
        # Spot-check indentation
        assert "  " in raw


# ---------------------------------------------------------------------------
# Tests: merge — into existing file
# ---------------------------------------------------------------------------

class TestMergeIntoExisting:
    def test_preserves_existing_scalar(
        self, claude_home: Path, sample_additions: dict
    ) -> None:
        """Scalar values in existing settings must never be overwritten."""
        _write_settings(claude_home, {"model": "claude-opus-4-7"})
        result = sm.merge(claude_home, sample_additions)
        # sample_additions has model="claude-sonnet-4-6", existing has "claude-opus-4-7"
        assert result["model"] == "claude-opus-4-7"

    def test_copies_absent_keys(
        self, claude_home: Path, sample_additions: dict
    ) -> None:
        _write_settings(claude_home, {"theme": "dark"})
        result = sm.merge(claude_home, sample_additions)
        assert result["theme"] == "dark"
        assert result["model"] == "claude-sonnet-4-6"

    def test_appends_to_existing_list(self, claude_home: Path) -> None:
        _write_settings(
            claude_home,
            {"permissions": {"allow": ["Bash(git status)"]}},
        )
        additions = {"permissions": {"allow": ["Bash(git *)"]}}
        result = sm.merge(claude_home, additions)
        allows = result["permissions"]["allow"]
        assert "Bash(git status)" in allows
        assert "Bash(git *)" in allows

    def test_recurses_into_nested_dict(self, claude_home: Path) -> None:
        _write_settings(
            claude_home,
            {"hooks": {"UserPromptSubmit": [{"matcher": "old"}]}},
        )
        additions = {"hooks": {"Stop": [{"matcher": "new"}]}}
        result = sm.merge(claude_home, additions)
        assert "UserPromptSubmit" in result["hooks"]
        assert "Stop" in result["hooks"]


# ---------------------------------------------------------------------------
# Tests: idempotence
# ---------------------------------------------------------------------------

class TestIdempotence:
    def test_double_merge_produces_same_file(
        self, claude_home: Path, sample_additions: dict
    ) -> None:
        sm.merge(claude_home, sample_additions)
        content_after_first = sm.settings_path(claude_home).read_text(encoding="utf-8")

        sm.merge(claude_home, sample_additions)
        content_after_second = sm.settings_path(claude_home).read_text(encoding="utf-8")

        assert content_after_first == content_after_second

    def test_list_not_doubled_on_second_merge(self, claude_home: Path) -> None:
        additions = {
            "hooks": {
                "UserPromptSubmit": [
                    {"matcher": ".*", "hooks": [{"type": "command", "command": "echo hi"}]}
                ]
            }
        }
        sm.merge(claude_home, additions)
        sm.merge(claude_home, additions)
        result = _read_settings(claude_home)
        hooks_list = result["hooks"]["UserPromptSubmit"]
        assert len(hooks_list) == 1, f"Expected 1 hook entry, got {len(hooks_list)}"

    def test_triple_merge_still_idempotent(self, claude_home: Path) -> None:
        additions = {"permissions": {"allow": ["Bash(npm *)"]}}
        sm.merge(claude_home, additions)
        sm.merge(claude_home, additions)
        sm.merge(claude_home, additions)
        result = _read_settings(claude_home)
        allows = result["permissions"]["allow"]
        assert allows.count("Bash(npm *)") == 1

    def test_scalar_not_overwritten_on_repeat(self, claude_home: Path) -> None:
        _write_settings(claude_home, {"model": "claude-haiku-4-5"})
        additions = {"model": "claude-sonnet-4-6"}
        sm.merge(claude_home, additions)
        sm.merge(claude_home, additions)
        result = _read_settings(claude_home)
        assert result["model"] == "claude-haiku-4-5"


# ---------------------------------------------------------------------------
# Tests: file encoding
# ---------------------------------------------------------------------------

class TestEncoding:
    def test_utf8_no_bom(self, claude_home: Path) -> None:
        sm.merge(claude_home, {"name": "André"})
        raw_bytes = sm.settings_path(claude_home).read_bytes()
        # UTF-8 BOM is EF BB BF
        assert not raw_bytes.startswith(b"\xef\xbb\xbf")

    def test_unicode_preserved(self, claude_home: Path) -> None:
        sm.merge(claude_home, {"greeting": "こんにちは"})
        result = _read_settings(claude_home)
        assert result["greeting"] == "こんにちは"
