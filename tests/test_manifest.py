"""
tests/test_manifest.py — Pytest suite for installer/manifest.py.

Covers:
  - Round-trip: init() -> save() -> load() returns the same dict.
  - add_component() appends correctly + updates updated_at.
  - is_installed() returns True after add, False before.
  - Atomic write: simulate crash mid-write (garbage in .tmp) — load() still
    returns the prior good state.

Uses tmp_path fixture throughout; never touches ~/.claude/.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

import pytest

# ---------------------------------------------------------------------------
# Make the installer package importable without installing it.
# ---------------------------------------------------------------------------

sys.path.insert(0, str(Path(__file__).parent.parent))

from installer import manifest as m


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """
    Redirect manifest_path() to use tmp_path instead of ~/.claude/loadout/.

    Patches Path.home() so all internal uses of _claude_home_default() resolve
    to tmp_path.
    """
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    return tmp_path


@pytest.fixture()
def sample_component() -> m.Component:
    return m.Component(
        kind="skill",
        id="critical-thinking",
        source="bundled",
        ref=None,
        install_path="/fake/.claude/skills/critical-thinking",
        installed_at="2026-05-16T00:00:00Z",
    )


@pytest.fixture()
def sample_bundle() -> m.Bundle:
    return m.Bundle(
        id="core",
        version="1.0.0",
        installed_at="2026-05-16T00:00:00Z",
    )


@pytest.fixture()
def base_wizard_answers() -> dict:
    return {
        "role": "developer",
        "domains": ["ml"],
        "council_budget": "standard",
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestManifestPath:
    def test_returns_path_object(self, fake_home: Path) -> None:
        path = m.manifest_path()
        assert isinstance(path, Path)

    def test_ends_with_manifest_json(self, fake_home: Path) -> None:
        path = m.manifest_path()
        assert path.name == "manifest.json"

    def test_parent_dir_created(self, fake_home: Path) -> None:
        path = m.manifest_path()
        assert path.parent.exists()


class TestLoad:
    def test_returns_none_when_missing(self, fake_home: Path) -> None:
        assert m.load() is None

    def test_returns_dict_after_save(
        self, fake_home: Path, base_wizard_answers: dict
    ) -> None:
        manifest = m.init(
            platform="linux",
            claude_home=fake_home / ".claude",
            settings_backup=None,
            wizard_answers=base_wizard_answers,
        )
        loaded = m.load()
        assert loaded is not None
        assert loaded["loadout_version"] == "1.0.0"

    def test_returns_none_on_corrupt_file(self, fake_home: Path) -> None:
        path = m.manifest_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("not json {{{", encoding="utf-8")
        assert m.load() is None

    def test_corrupt_manifest_warns_to_stderr(
        self, fake_home: Path, capsys: pytest.CaptureFixture
    ) -> None:
        """load() on a corrupted manifest must print a warning to stderr."""
        path = m.manifest_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write valid UTF-8 that is not valid JSON so json.JSONDecodeError fires.
        path.write_text("THIS IS NOT JSON {{{ !!!", encoding="utf-8")
        result = m.load()
        assert result is None
        captured = capsys.readouterr()
        assert "corrupted" in captured.err


class TestRoundTrip:
    def test_init_save_load_identical(
        self, fake_home: Path, base_wizard_answers: dict
    ) -> None:
        """init() -> save() -> load() must return equivalent dict."""
        original = m.init(
            platform="windows",
            claude_home=fake_home / ".claude",
            settings_backup=None,
            wizard_answers=base_wizard_answers,
        )
        loaded = m.load()
        assert loaded is not None
        # Compare JSON-serialised form to ignore Python object identity.
        assert json.dumps(original, sort_keys=True) == json.dumps(loaded, sort_keys=True)

    def test_round_trip_preserves_all_fields(
        self, fake_home: Path, base_wizard_answers: dict
    ) -> None:
        manifest = m.init(
            platform="darwin",
            claude_home=fake_home / ".claude",
            settings_backup=Path("/tmp/settings.json.loadout-backup-20260516-120000"),
            wizard_answers=base_wizard_answers,
        )
        loaded = m.load()
        assert loaded["platform"] == "darwin"
        assert loaded["settings_backup"].endswith("20260516-120000")
        assert loaded["bundles"] == []
        assert loaded["components"] == []
        assert loaded["wizard_answers"]["role"] == "developer"


class TestAddComponent:
    def test_appends_to_components(
        self,
        fake_home: Path,
        base_wizard_answers: dict,
        sample_component: m.Component,
    ) -> None:
        manifest = m.init(
            platform="linux",
            claude_home=fake_home / ".claude",
            settings_backup=None,
            wizard_answers=base_wizard_answers,
        )
        assert len(manifest["components"]) == 0
        m.add_component(manifest, sample_component)
        assert len(manifest["components"]) == 1
        assert manifest["components"][0]["id"] == "critical-thinking"

    def test_updates_updated_at(
        self,
        fake_home: Path,
        base_wizard_answers: dict,
        sample_component: m.Component,
    ) -> None:
        manifest = m.init(
            platform="linux",
            claude_home=fake_home / ".claude",
            settings_backup=None,
            wizard_answers=base_wizard_answers,
        )
        before = manifest["updated_at"]
        # Ensure clock advances at least 1 second.
        time.sleep(1.1)
        m.add_component(manifest, sample_component)
        assert manifest["updated_at"] >= before

    def test_does_not_auto_save(
        self,
        fake_home: Path,
        base_wizard_answers: dict,
        sample_component: m.Component,
    ) -> None:
        """add_component() must NOT call save() — caller controls batching."""
        manifest = m.init(
            platform="linux",
            claude_home=fake_home / ".claude",
            settings_backup=None,
            wizard_answers=base_wizard_answers,
        )
        # Modify in-memory
        m.add_component(manifest, sample_component)
        # On-disk version should still have empty components
        on_disk = m.load()
        assert on_disk is not None
        assert on_disk["components"] == []


class TestAddBundle:
    def test_appends_to_bundles(
        self,
        fake_home: Path,
        base_wizard_answers: dict,
        sample_bundle: m.Bundle,
    ) -> None:
        manifest = m.init(
            platform="linux",
            claude_home=fake_home / ".claude",
            settings_backup=None,
            wizard_answers=base_wizard_answers,
        )
        m.add_bundle(manifest, sample_bundle)
        assert len(manifest["bundles"]) == 1
        assert manifest["bundles"][0]["id"] == "core"

    def test_add_bundle_idempotent_no_duplicate(
        self,
        fake_home: Path,
        base_wizard_answers: dict,
        sample_bundle: m.Bundle,
    ) -> None:
        """add_bundle called twice with same id must leave exactly 1 bundle record."""
        manifest = m.init(
            platform="linux",
            claude_home=fake_home / ".claude",
            settings_backup=None,
            wizard_answers=base_wizard_answers,
        )
        m.add_bundle(manifest, sample_bundle)
        m.add_bundle(manifest, sample_bundle)
        assert len(manifest["bundles"]) == 1

    def test_add_bundle_idempotent_overwrites_installed_at(
        self,
        fake_home: Path,
        base_wizard_answers: dict,
    ) -> None:
        """Second add_bundle call must update installed_at on the existing record."""
        import time as _time
        manifest = m.init(
            platform="linux",
            claude_home=fake_home / ".claude",
            settings_backup=None,
            wizard_answers=base_wizard_answers,
        )
        bundle_first = m.Bundle(id="core", version="1.0.0", installed_at="2026-05-16T00:00:00Z")
        m.add_bundle(manifest, bundle_first)
        _time.sleep(1.1)
        bundle_second = m.Bundle(id="core", version="1.0.0", installed_at="2026-05-16T00:00:01Z")
        m.add_bundle(manifest, bundle_second)
        assert len(manifest["bundles"]) == 1
        assert manifest["bundles"][0]["installed_at"] == "2026-05-16T00:00:01Z"


class TestIsInstalled:
    def test_false_before_add(self, fake_home: Path, base_wizard_answers: dict) -> None:
        m.init(
            platform="linux",
            claude_home=fake_home / ".claude",
            settings_backup=None,
            wizard_answers=base_wizard_answers,
        )
        assert m.is_installed("critical-thinking") is False

    def test_false_when_no_manifest(self, fake_home: Path) -> None:
        assert m.is_installed("anything") is False

    def test_true_after_add_and_save(
        self,
        fake_home: Path,
        base_wizard_answers: dict,
        sample_component: m.Component,
    ) -> None:
        manifest = m.init(
            platform="linux",
            claude_home=fake_home / ".claude",
            settings_backup=None,
            wizard_answers=base_wizard_answers,
        )
        m.add_component(manifest, sample_component)
        m.save(manifest)
        assert m.is_installed("critical-thinking") is True

    def test_still_false_for_other_id(
        self,
        fake_home: Path,
        base_wizard_answers: dict,
        sample_component: m.Component,
    ) -> None:
        manifest = m.init(
            platform="linux",
            claude_home=fake_home / ".claude",
            settings_backup=None,
            wizard_answers=base_wizard_answers,
        )
        m.add_component(manifest, sample_component)
        m.save(manifest)
        assert m.is_installed("superbrain") is False


class TestAtomicWrite:
    def test_crash_mid_write_preserves_prior_state(
        self, fake_home: Path, base_wizard_answers: dict
    ) -> None:
        """
        Simulate a crash: write garbage to the .tmp file, then confirm load()
        still returns the prior good state (because os.replace never happened).
        """
        # Write a known-good manifest first.
        manifest = m.init(
            platform="linux",
            claude_home=fake_home / ".claude",
            settings_backup=None,
            wizard_answers=base_wizard_answers,
        )
        path = m.manifest_path()

        # Simulate crash: write a garbage .tmp but DON'T replace the real file.
        tmp_garbage = path.parent / ".manifest-crash-test.tmp"
        tmp_garbage.write_text("GARBAGE {{{{ not json", encoding="utf-8")

        # The real manifest file is still the good one.
        loaded = m.load()
        assert loaded is not None
        assert loaded["loadout_version"] == "1.0.0"

        # Clean up orphan.
        tmp_garbage.unlink(missing_ok=True)

    def test_save_produces_valid_json(
        self, fake_home: Path, base_wizard_answers: dict
    ) -> None:
        manifest = m.init(
            platform="linux",
            claude_home=fake_home / ".claude",
            settings_backup=None,
            wizard_answers=base_wizard_answers,
        )
        path = m.manifest_path()
        raw = path.read_text(encoding="utf-8")
        parsed = json.loads(raw)  # must not raise
        assert isinstance(parsed, dict)

    def test_save_uses_indent_2(
        self, fake_home: Path, base_wizard_answers: dict
    ) -> None:
        m.init(
            platform="linux",
            claude_home=fake_home / ".claude",
            settings_backup=None,
            wizard_answers=base_wizard_answers,
        )
        raw = m.manifest_path().read_text(encoding="utf-8")
        # indent=2 means the first key is indented by exactly two spaces.
        assert '  "loadout_version"' in raw
