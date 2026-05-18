"""tests/test_main_integration.py — End-to-end smoke tests for installer/__main__.py.

Covers:
  - extras_enabled is populated from wizard answers (Blocker 1).
  - Manifest bundles list has no duplicates after a full install run.
  - Re-running main() exits with code 2 and prints the already-installed message.

All filesystem operations use tmp_path; subprocess.run and wizard.run are mocked.
Never touches real ~/.claude/.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

WIZARD_ANSWERS = {
    "role": "developer",
    "domains": ["ml"],
    "extras": {"proactive": True, "dashboard": False, "persona": True},
    "council_budget": "standard",
}


@pytest.fixture()
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect Path.home() to tmp_path for the entire test."""
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    return tmp_path


def _run_main_with_mocks(fake_home: Path) -> int:
    """Run installer.main() with wizard and subprocess mocked out."""
    import warnings
    mock_proc = MagicMock()
    mock_proc.returncode = 0
    mock_proc.stdout = ""
    mock_proc.stderr = ""

    with patch("installer.wizard.run", return_value=WIZARD_ANSWERS):
        with patch("installer.bundle_install.subprocess.run", return_value=mock_proc):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                from installer.__main__ import main
                return main()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestMainIntegration:
    def test_manifest_file_created(self, fake_home: Path) -> None:
        """manifest.json must exist after a successful main() call."""
        exit_code = _run_main_with_mocks(fake_home)
        assert exit_code == 0
        manifest_path = fake_home / ".claude" / "loadout" / "manifest.json"
        assert manifest_path.exists(), "manifest.json not created"

    def test_extras_enabled_populated_correctly(self, fake_home: Path) -> None:
        """extras_enabled must contain only keys with True values from wizard answers."""
        _run_main_with_mocks(fake_home)
        manifest_path = fake_home / ".claude" / "loadout" / "manifest.json"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert set(data["extras_enabled"]) == {"proactive", "persona"}, (
            f"extras_enabled mismatch: {data['extras_enabled']}"
        )
        assert "dashboard" not in data["extras_enabled"]

    def test_extras_enabled_not_empty(self, fake_home: Path) -> None:
        """extras_enabled must not be [] when the wizard returned truthy extras."""
        _run_main_with_mocks(fake_home)
        manifest_path = fake_home / ".claude" / "loadout" / "manifest.json"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert len(data["extras_enabled"]) > 0

    def test_bundles_no_duplicates(self, fake_home: Path) -> None:
        """manifest bundles list must have exactly 2 entries (core + developer), no duplicates."""
        _run_main_with_mocks(fake_home)
        manifest_path = fake_home / ".claude" / "loadout" / "manifest.json"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        bundle_ids = [b["id"] for b in data["bundles"]]
        assert len(bundle_ids) == len(set(bundle_ids)), (
            f"Duplicate bundle ids: {bundle_ids}"
        )
        assert set(bundle_ids) == {"core", "developer"}, (
            f"Expected core+developer bundles, got: {bundle_ids}"
        )

    def test_rerun_exits_with_code_2(self, fake_home: Path, capsys: pytest.CaptureFixture) -> None:
        """Re-running main() when already installed must exit with code 2."""
        # First run — must succeed.
        code1 = _run_main_with_mocks(fake_home)
        assert code1 == 0

        # Second run — must refuse with code 2.
        code2 = _run_main_with_mocks(fake_home)
        assert code2 == 2

    def test_rerun_prints_already_installed_message(
        self, fake_home: Path, capsys: pytest.CaptureFixture
    ) -> None:
        """Re-running must print the 'already installed' message to stderr."""
        _run_main_with_mocks(fake_home)
        capsys.readouterr()  # clear first run output
        _run_main_with_mocks(fake_home)
        captured = capsys.readouterr()
        assert "already installed" in captured.err.lower()
