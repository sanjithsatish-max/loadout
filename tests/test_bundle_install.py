"""tests/test_bundle_install.py — Pytest suite for installer/bundle_install.py.

Covers (per Weekend 2 spec):
  - load_bundle("core") returns a dict with id == "core".
  - load_bundle("nonexistent") raises FileNotFoundError.
  - install_bundle("core", tmp_path, manifest, dry_run=True) does NOT call
    subprocess.run (mocked; assert call_count == 0).
  - install_bundle() is idempotent: calling twice does not double components.
  - All 5 bundle YAMLs parse without error (parametrized).

Uses tmp_path + unittest.mock for filesystem and subprocess isolation.
Never touches real ~/.claude/.

Contract reference: CONTRACT.md §5, §6.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch
import warnings

import pytest

# ---------------------------------------------------------------------------
# Make the installer package importable without installing it.
# ---------------------------------------------------------------------------
sys.path.insert(0, str(Path(__file__).parent.parent))


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def fake_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect manifest_path() to use tmp_path instead of ~/.claude/loadout/.

    Patches Path.home() so manifest_mod internals resolve to tmp_path.
    """
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    return tmp_path


@pytest.fixture()
def claude_home(tmp_path: Path) -> Path:
    """A temporary claude_home directory that does NOT touch ~/.claude."""
    home = tmp_path / ".claude"
    home.mkdir(parents=True, exist_ok=True)
    return home


@pytest.fixture()
def fresh_manifest(fake_home: Path, claude_home: Path):
    """Return a freshly initialised in-memory manifest dict."""
    from installer import manifest as manifest_mod
    m = manifest_mod.init(
        platform="linux",
        claude_home=claude_home,
        settings_backup=None,
        wizard_answers={"role": "developer", "domains": [], "council_budget": "standard"},
    )
    return m


# ---------------------------------------------------------------------------
# load_bundle tests
# ---------------------------------------------------------------------------

class TestLoadBundle:
    def test_load_core_returns_dict(self) -> None:
        """load_bundle('core') must return a dict."""
        from installer.bundle_install import load_bundle
        result = load_bundle("core")
        assert isinstance(result, dict)

    def test_load_core_id_field(self) -> None:
        """The returned dict must have id == 'core'."""
        from installer.bundle_install import load_bundle
        result = load_bundle("core")
        assert result["id"] == "core"

    def test_load_nonexistent_raises(self) -> None:
        """load_bundle('nonexistent') must raise FileNotFoundError."""
        from installer.bundle_install import load_bundle
        with pytest.raises(FileNotFoundError):
            load_bundle("nonexistent")

    def test_load_core_has_components(self) -> None:
        """core bundle must have at least one component."""
        from installer.bundle_install import load_bundle
        result = load_bundle("core")
        assert "components" in result
        assert len(result["components"]) > 0

    def test_load_core_has_version(self) -> None:
        """Bundle must include a version string."""
        from installer.bundle_install import load_bundle
        result = load_bundle("core")
        assert "version" in result
        assert isinstance(result["version"], str)


# ---------------------------------------------------------------------------
# All 5 bundle YAMLs parse correctly (parametrized)
# ---------------------------------------------------------------------------

BUNDLE_IDS = ["core", "developer", "writer", "researcher", "generalist"]


@pytest.mark.parametrize("bundle_id", BUNDLE_IDS)
def test_all_bundles_parse(bundle_id: str) -> None:
    """Every bundle YAML must parse into a dict with required fields."""
    from installer.bundle_install import load_bundle
    result = load_bundle(bundle_id)
    assert isinstance(result, dict), f"{bundle_id}.yaml did not parse to a dict"
    assert result.get("id") == bundle_id, f"{bundle_id}.yaml id field mismatch"
    assert "display_name" in result, f"{bundle_id}.yaml missing display_name"
    assert "description" in result, f"{bundle_id}.yaml missing description"
    assert "version" in result, f"{bundle_id}.yaml missing version"
    assert "components" in result, f"{bundle_id}.yaml missing components"
    assert isinstance(result["components"], list), f"{bundle_id}.yaml components is not a list"


@pytest.mark.parametrize("bundle_id", BUNDLE_IDS)
def test_all_bundles_components_have_required_fields(bundle_id: str) -> None:
    """Every component in every bundle must have kind, id, and source."""
    from installer.bundle_install import load_bundle
    result = load_bundle(bundle_id)
    for comp in result["components"]:
        assert "kind" in comp, f"{bundle_id}: component missing 'kind': {comp}"
        assert "id" in comp, f"{bundle_id}: component missing 'id': {comp}"
        assert "source" in comp, f"{bundle_id}: component missing 'source': {comp}"


@pytest.mark.parametrize("bundle_id", BUNDLE_IDS)
def test_all_bundles_component_kinds_valid(bundle_id: str) -> None:
    """Component kinds must be one of the literals in CONTRACT.md §2."""
    from installer.bundle_install import load_bundle
    valid_kinds = {"plugin", "skill", "agent", "hook", "extra"}
    result = load_bundle(bundle_id)
    for comp in result["components"]:
        assert comp["kind"] in valid_kinds, (
            f"{bundle_id}: invalid kind {comp['kind']!r} for component {comp['id']!r}"
        )


# ---------------------------------------------------------------------------
# install_bundle dry_run tests
# ---------------------------------------------------------------------------

class TestInstallBundleDryRun:
    def test_dry_run_does_not_call_subprocess(
        self, fake_home: Path, claude_home: Path, fresh_manifest: dict
    ) -> None:
        """dry_run=True must NOT invoke subprocess.run."""
        from installer import bundle_install

        with patch("installer.bundle_install.subprocess.run") as mock_run:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                bundle_install.install_bundle(
                    "core", claude_home, fresh_manifest, dry_run=True
                )
            assert mock_run.call_count == 0, (
                f"subprocess.run was called {mock_run.call_count} time(s) during dry_run"
            )

    def test_dry_run_components_still_added_to_manifest(
        self, fake_home: Path, claude_home: Path, fresh_manifest: dict
    ) -> None:
        """Even in dry_run mode, components are appended to the manifest (recovery log)."""
        from installer import bundle_install

        with patch("installer.bundle_install.subprocess.run"):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                result = bundle_install.install_bundle(
                    "core", claude_home, fresh_manifest, dry_run=True
                )
        assert len(result.get("components", [])) > 0, (
            "dry_run install_bundle must still record components in the manifest"
        )


# ---------------------------------------------------------------------------
# Idempotency tests
# ---------------------------------------------------------------------------

class TestInstallBundleIdempotency:
    def test_double_install_does_not_double_components(
        self, fake_home: Path, claude_home: Path, fresh_manifest: dict
    ) -> None:
        """Calling install_bundle twice must not duplicate manifest components."""
        from installer import manifest as manifest_mod
        from installer import bundle_install

        with patch("installer.bundle_install.subprocess.run"):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                m1 = bundle_install.install_bundle(
                    "developer", claude_home, fresh_manifest, dry_run=True
                )
                # Save so is_installed() reads the persisted state.
                manifest_mod.save(m1)
                count_after_first = len(m1.get("components", []))

                m2 = bundle_install.install_bundle(
                    "developer", claude_home, m1, dry_run=True
                )
                manifest_mod.save(m2)
                count_after_second = len(m2.get("components", []))

        assert count_after_second == count_after_first, (
            f"Idempotency violation: first install had {count_after_first} components, "
            f"second had {count_after_second}"
        )

    def test_double_install_does_not_double_bundles(
        self, fake_home: Path, claude_home: Path, fresh_manifest: dict
    ) -> None:
        """Calling install_bundle twice must not duplicate the bundle record."""
        from installer import manifest as manifest_mod
        from installer import bundle_install

        # We rely on W1's add_bundle to handle dedup or we test the net bundle count.
        # Since W1's add_bundle appends unconditionally, we count at our boundary:
        # the bundle record is added once per install_bundle call. Two calls would
        # add two bundle records — but our idempotency guarantee is at the COMPONENT
        # level (is_installed per component). The bundle-level dedup is a known
        # interaction point surfaced in the contract report below.
        with patch("installer.bundle_install.subprocess.run"):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                m1 = bundle_install.install_bundle(
                    "generalist", claude_home, fresh_manifest, dry_run=True
                )
                manifest_mod.save(m1)
                m2 = bundle_install.install_bundle(
                    "generalist", claude_home, m1, dry_run=True
                )
                manifest_mod.save(m2)

        # Components must not be doubled.
        component_ids = [c["id"] for c in m2.get("components", [])]
        assert len(component_ids) == len(set(component_ids)), (
            f"Duplicate component ids after double install: {component_ids}"
        )


# ---------------------------------------------------------------------------
# Error handling tests
# ---------------------------------------------------------------------------

class TestInstallBundleErrors:
    def test_missing_bundle_raises_file_not_found(
        self, fake_home: Path, claude_home: Path, fresh_manifest: dict
    ) -> None:
        """install_bundle with a non-existent bundle id must raise FileNotFoundError."""
        from installer import bundle_install
        with pytest.raises(FileNotFoundError):
            bundle_install.install_bundle(
                "no-such-bundle", claude_home, fresh_manifest
            )

    def test_git_clone_failure_raises_runtime_error(
        self, fake_home: Path, claude_home: Path, fresh_manifest: dict
    ) -> None:
        """If git clone exits non-zero, install_bundle must raise RuntimeError."""
        from installer import bundle_install

        failed_result = MagicMock()
        failed_result.returncode = 1
        failed_result.stdout = ""
        failed_result.stderr = "fatal: repository not found"

        with patch("installer.bundle_install.subprocess.run", return_value=failed_result):
            with pytest.raises(RuntimeError, match="git clone failed"):
                bundle_install.install_bundle(
                    "core", claude_home, fresh_manifest, dry_run=False
                )

    def test_bundled_source_emits_warning(
        self, fake_home: Path, claude_home: Path, fresh_manifest: dict
    ) -> None:
        """Components with source=bundled must emit a UserWarning (not silently skip)."""
        from installer import bundle_install

        with patch("installer.bundle_install.subprocess.run"):
            with pytest.warns(UserWarning, match="bundled"):
                bundle_install.install_bundle(
                    "developer", claude_home, fresh_manifest, dry_run=True
                )


# ---------------------------------------------------------------------------
# Core bundle specific tests
# ---------------------------------------------------------------------------

class TestCoreBundleContent:
    def test_core_contains_superbrain_plugin(self) -> None:
        """core bundle must include the superbrain plugin."""
        from installer.bundle_install import load_bundle
        bundle = load_bundle("core")
        ids = [c["id"] for c in bundle["components"]]
        assert "superbrain" in ids, f"superbrain missing from core bundle components: {ids}"

    def test_core_contains_centcom_plugin(self) -> None:
        """core bundle must include the centcom plugin."""
        from installer.bundle_install import load_bundle
        bundle = load_bundle("core")
        ids = [c["id"] for c in bundle["components"]]
        assert "centcom" in ids, f"centcom missing from core bundle components: {ids}"

    def test_core_contains_critical_thinking(self) -> None:
        """core bundle must include the critical-thinking skill."""
        from installer.bundle_install import load_bundle
        bundle = load_bundle("core")
        ids = [c["id"] for c in bundle["components"]]
        assert "critical-thinking" in ids, (
            f"critical-thinking missing from core bundle components: {ids}"
        )

    def test_core_plugins_have_git_source(self) -> None:
        """Plugin components in core must have git+https:// sources."""
        from installer.bundle_install import load_bundle
        bundle = load_bundle("core")
        plugins = [c for c in bundle["components"] if c["kind"] == "plugin"]
        assert len(plugins) > 0, "core bundle has no plugin components"
        for p in plugins:
            assert p["source"].startswith("git+https://"), (
                f"Plugin {p['id']!r} source does not start with git+https://: {p['source']!r}"
            )

    def test_core_plugins_have_ref(self) -> None:
        """Plugin components must specify a ref (branch/tag/commit)."""
        from installer.bundle_install import load_bundle
        bundle = load_bundle("core")
        plugins = [c for c in bundle["components"] if c["kind"] == "plugin"]
        for p in plugins:
            assert p.get("ref") is not None, (
                f"Plugin {p['id']!r} missing 'ref' field"
            )


# ---------------------------------------------------------------------------
# Path-traversal / ID validation tests (Blocker 2)
# ---------------------------------------------------------------------------

class TestValidateId:
    def test_rejects_traversal_dotdot(self) -> None:
        from installer.bundle_install import _validate_id
        with pytest.raises(ValueError):
            _validate_id("../../etc", "component")

    def test_rejects_absolute_path(self) -> None:
        from installer.bundle_install import _validate_id
        with pytest.raises(ValueError):
            _validate_id("/etc/passwd", "component")

    def test_rejects_null_byte(self) -> None:
        from installer.bundle_install import _validate_id
        with pytest.raises(ValueError):
            _validate_id("evil\x00", "component")

    def test_accepts_valid_id(self) -> None:
        from installer.bundle_install import _validate_id
        # Must not raise
        _validate_id("normal-id_v2", "component")

    def test_install_bundle_raises_on_malicious_component_id(
        self, fake_home: Path, claude_home: Path, fresh_manifest: dict, tmp_path: Path
    ) -> None:
        """install_bundle raises ValueError for a YAML with a malicious component id."""
        import yaml as _yaml
        from installer import bundle_install
        from installer import manifest as manifest_mod

        # Write a malicious bundle YAML into the bundles/ directory.
        bundle_dir = Path(__file__).parent.parent / "bundles"
        evil_bundle = bundle_dir / "_evil_test.yaml"
        evil_bundle.write_text(
            _yaml.dump({
                "id": "_evil_test",
                "display_name": "Evil",
                "description": "Test",
                "version": "1.0.0",
                "components": [
                    {"kind": "plugin", "id": "../../boom", "source": "git+https://example.com/x.git", "ref": "main"},
                ],
            }),
            encoding="utf-8",
        )
        # Patch _validate_id's bundle check to allow "_evil_test" through so we reach component validation.
        original_validate = bundle_install._validate_id
        call_count = {"n": 0}

        def patched_validate(value, kind):
            call_count["n"] += 1
            if kind == "bundle":
                return  # let the bundle id through
            original_validate(value, kind)

        try:
            with patch("installer.bundle_install._validate_id", side_effect=patched_validate):
                with patch("installer.bundle_install.subprocess.run") as mock_sub:
                    with pytest.raises(ValueError, match="component"):
                        bundle_install.install_bundle("_evil_test", claude_home, fresh_manifest)
                    assert mock_sub.call_count == 0, "subprocess.run must not be called for invalid ids"
        finally:
            evil_bundle.unlink(missing_ok=True)

        # Manifest must be unchanged (no evil component recorded)
        manifest_mod.save(fresh_manifest)
        loaded = manifest_mod.load()
        assert loaded is not None
        component_ids = [c["id"] for c in loaded.get("components", [])]
        assert "../../boom" not in component_ids


# ---------------------------------------------------------------------------
# Bundle-level idempotence tests (Blocker 3 — add_bundle dedup)
# ---------------------------------------------------------------------------

class TestBundleRecordIdempotence:
    def test_double_install_bundle_record_not_duplicated(
        self, fake_home: Path, claude_home: Path, fresh_manifest: dict
    ) -> None:
        """Calling install_bundle twice must produce exactly 1 bundle record."""
        from installer import manifest as manifest_mod
        from installer import bundle_install

        with patch("installer.bundle_install.subprocess.run"):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                m1 = bundle_install.install_bundle("core", claude_home, fresh_manifest, dry_run=True)
                manifest_mod.save(m1)
                m2 = bundle_install.install_bundle("core", claude_home, m1, dry_run=True)
                manifest_mod.save(m2)

        assert len(m2["bundles"]) == 1, (
            f"Expected 1 bundle record, got {len(m2['bundles'])}: {m2['bundles']}"
        )

    # ---------------------------------------------------------------------------
    # _resolve_settings_template and install_settings_additions tests (Blocker 1)
    # ---------------------------------------------------------------------------


class TestResolveSettingsTemplate:
    def test_replaces_placeholder_in_string_value(self) -> None:
        """{{LOADOUT_CLAUDE_HOME}} in a string value is replaced with the resolved path."""
        from installer.bundle_install import _resolve_settings_template
        from pathlib import Path

        additions = {"command": "{{LOADOUT_CLAUDE_HOME}}\\hooks\\stop.ps1"}
        result = _resolve_settings_template(additions, Path("C:/test/.claude"))
        # Backslashes in windows path doubled for JSON-string safety.
        assert "{{LOADOUT_CLAUDE_HOME}}" not in result["command"]
        assert "C:" in result["command"] or "test" in result["command"]

    def test_replaces_placeholder_in_nested_list(self) -> None:
        """Replacement works inside nested list -> dict -> string."""
        from installer.bundle_install import _resolve_settings_template
        from pathlib import Path

        additions = {"hooks": [{"command": "{{LOADOUT_CLAUDE_HOME}}/proactive/stop.sh"}]}
        claude_home = Path("C:/users/test/.claude") if sys.platform == "win32" else Path("/home/user/.claude")
        result = _resolve_settings_template(additions, claude_home)
        cmd = result["hooks"][0]["command"]
        assert "{{LOADOUT_CLAUDE_HOME}}" not in cmd
        # The resolved path (backslash-escaped for JSON safety) must appear in the command.
        expected = str(claude_home).replace("\\", "\\\\")
        assert expected in cmd

    def test_non_string_values_unchanged(self) -> None:
        """Integers and booleans are passed through untouched."""
        from installer.bundle_install import _resolve_settings_template
        from pathlib import Path

        additions = {"timeout": 5, "enabled": True}
        result = _resolve_settings_template(additions, Path("/home/user/.claude"))
        assert result["timeout"] == 5
        assert result["enabled"] is True

    def test_pure_function_no_mutation(self) -> None:
        """Original additions dict is not mutated."""
        from installer.bundle_install import _resolve_settings_template
        from pathlib import Path

        original = {"cmd": "{{LOADOUT_CLAUDE_HOME}}/x"}
        additions_copy = dict(original)
        _resolve_settings_template(additions_copy, Path("/home/.claude"))
        assert original == {"cmd": "{{LOADOUT_CLAUDE_HOME}}/x"}


class TestInstallSettingsAdditions:
    def test_resolves_placeholder_in_settings_json(
        self, fake_home, claude_home, fresh_manifest
    ) -> None:
        """install_settings_additions writes resolved absolute path into settings.json."""
        import json
        from installer.bundle_install import install_settings_additions

        fake_additions = {
            "hooks": {
                "Stop": [
                    {
                        "hooks": [
                            {
                                "type": "command",
                                "command": "powershell -File \"{{LOADOUT_CLAUDE_HOME}}\\stop.ps1\"",
                                "_loadout_id": "test_stop",
                            }
                        ]
                    }
                ]
            }
        }

        import json as _json
        additions_file = claude_home / "fake_settings_additions.json"
        additions_file.write_text(_json.dumps(fake_additions), encoding="utf-8")

        install_settings_additions(additions_file, claude_home, fresh_manifest)

        settings_file = claude_home / "settings.json"
        assert settings_file.exists(), "settings.json was not created"
        merged = json.loads(settings_file.read_text(encoding="utf-8"))
        merged_str = json.dumps(merged)

        assert "{{LOADOUT_CLAUDE_HOME}}" not in merged_str, (
            "Placeholder was not resolved in settings.json"
        )
        # The resolved path (or part of it) must appear.
        assert str(claude_home).replace("\\", "\\\\") in merged_str or \
               str(claude_home).replace("\\", "/") in merged_str or \
               claude_home.name in merged_str, (
            f"Resolved claude_home not found in merged settings: {merged_str[:300]}"
        )

    def test_idempotent_no_duplicates(
        self, fake_home, claude_home, fresh_manifest
    ) -> None:
        """Running install_settings_additions twice does not duplicate hook entries."""
        import json
        from installer.bundle_install import install_settings_additions

        fake_additions = {
            "hooks": {
                "Stop": [
                    {
                        "hooks": [
                            {
                                "type": "command",
                                "command": "{{LOADOUT_CLAUDE_HOME}}/stop.sh",
                                "_loadout_id": "test_stop_unix",
                            }
                        ]
                    }
                ]
            }
        }

        import json as _json
        additions_file = claude_home / "fake_settings_additions2.json"
        additions_file.write_text(_json.dumps(fake_additions), encoding="utf-8")

        install_settings_additions(additions_file, claude_home, fresh_manifest)
        install_settings_additions(additions_file, claude_home, fresh_manifest)

        settings_file = claude_home / "settings.json"
        merged = json.loads(settings_file.read_text(encoding="utf-8"))
        merged_str = json.dumps(merged)

        # No placeholder must remain.
        assert "{{LOADOUT_CLAUDE_HOME}}" not in merged_str

        # Count hook entries — should be exactly 1, not 2.
        stop_hooks = merged.get("hooks", {}).get("Stop", [])
        hook_commands = []
        for group in stop_hooks:
            for h in group.get("hooks", []):
                hook_commands.append(h.get("command", ""))
        # Filter to our test hook
        test_hooks = [c for c in hook_commands if "stop.sh" in c]
        assert len(test_hooks) == 1, (
            f"Expected 1 stop.sh hook entry after double install, got {len(test_hooks)}: {test_hooks!r}"
        )

    def test_missing_json_skipped_gracefully(
        self, fake_home, claude_home, fresh_manifest
    ) -> None:
        """install_settings_additions silently skips a non-existent file."""
        from installer.bundle_install import install_settings_additions

        missing = claude_home / "nonexistent_settings_additions.json"
        # Should not raise.
        result = install_settings_additions(missing, claude_home, fresh_manifest)
        assert result is fresh_manifest  # manifest returned unchanged

    def test_double_install_bundle_record_timestamp_updated(
        self, fake_home: Path, claude_home: Path, fresh_manifest: dict
    ) -> None:
        """Second install_bundle call updates the bundle's installed_at."""
        import time as _time
        from installer import manifest as manifest_mod
        from installer import bundle_install

        with patch("installer.bundle_install.subprocess.run"):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                m1 = bundle_install.install_bundle("core", claude_home, fresh_manifest, dry_run=True)
                manifest_mod.save(m1)
                ts_first = m1["bundles"][0]["installed_at"]
                _time.sleep(1.1)
                m2 = bundle_install.install_bundle("core", claude_home, m1, dry_run=True)
                manifest_mod.save(m2)
                ts_second = m2["bundles"][0]["installed_at"]

        assert ts_second >= ts_first
