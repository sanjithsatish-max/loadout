"""installer/bundle_install.py — Weekend 2 deliverable.

Implements load_bundle() and install_bundle() per CONTRACT.md §6.

Responsibilities:
  - Parse bundle YAML definitions from <repo_root>/bundles/.
  - For plugin components: git-clone from source URL into ~/.claude/plugins/<id>.
  - For skill/agent components with source=bundled: log a warning; W5 ships the
    actual file-copy logic. Component is still appended to manifest so the
    contract invariant (manifest = recovery log) holds.
  - For hook/extra components: delegate to settings_merge.merge().
  - Idempotent: skips any component already recorded in the manifest.
  - dry_run=True prints commands instead of executing them.

W1 contract imports (DO NOT modify those modules):
  from . import manifest as manifest_mod
  from . import settings_merge
"""

from __future__ import annotations

import re
import subprocess
import sys
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

# ---------------------------------------------------------------------------
# ID validation — guard against path-traversal attacks
# ---------------------------------------------------------------------------

_VALID_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}$")


def _validate_id(value: str, kind: str) -> None:
    """Raise ValueError if value isn't a safe filesystem-segment id."""
    if not isinstance(value, str) or not _VALID_ID.match(value):
        raise ValueError(
            f"Invalid {kind} id: {value!r} (must match {_VALID_ID.pattern})"
        )

# W1 contract imports — W1 agent owns these modules.
from . import manifest as manifest_mod
from . import settings_merge

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _repo_root() -> Path:
    """Return the loadout repository root (parent of the installer/ package)."""
    return Path(__file__).parent.parent


def _now_iso() -> str:
    """Return current UTC time as ISO 8601 with Z suffix."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# Public API — CONTRACT.md §6
# ---------------------------------------------------------------------------

def load_bundle(bundle_id: str) -> dict[str, Any]:
    """Read and parse bundles/<bundle_id>.yaml.

    Parameters
    ----------
    bundle_id:
        The stem of the bundle file, e.g. ``"core"`` or ``"developer"``.

    Returns
    -------
    dict
        Parsed YAML contents of the bundle file.

    Raises
    ------
    FileNotFoundError
        If the bundle file does not exist.
    """
    _validate_id(bundle_id, "bundle")
    bundle_path = _repo_root() / "bundles" / f"{bundle_id}.yaml"
    if not bundle_path.exists():
        raise FileNotFoundError(
            f"Bundle file not found: {bundle_path}. "
            f"Valid bundle ids are: core, developer, writer, researcher, generalist."
        )
    with bundle_path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return data


def install_bundle(
    bundle_id: str,
    claude_home: Path,
    manifest: dict[str, Any],
    dry_run: bool = False,
) -> dict[str, Any]:
    """Install all components in a bundle into claude_home.

    Per CONTRACT.md §6:
    - Idempotent: skips components already recorded in the manifest.
    - plugin components: git-cloned from source URL @ ref.
    - skill/agent with source=bundled: logs a warning (W5 ships actual copy logic).
    - hook/extra: delegates to settings_merge.merge().
    - Appends each installed component via manifest_mod.add_component().
    - Caller is responsible for manifest_mod.save().
    - dry_run=True prints intent without executing.

    Parameters
    ----------
    bundle_id:
        Identifies which bundle YAML to load.
    claude_home:
        Resolved path to the user's ~/.claude directory.
    manifest:
        In-memory manifest dict (mutated in place and returned).
    dry_run:
        When True, print commands/actions instead of executing them.

    Returns
    -------
    dict
        The mutated manifest dict.

    Raises
    ------
    FileNotFoundError
        If the bundle YAML is missing.
    RuntimeError
        If a git clone fails (only in non-dry_run mode).
    """
    _validate_id(bundle_id, "bundle")
    bundle = load_bundle(bundle_id)

    # Record the bundle itself in the manifest (add_bundle is idempotent: upserts).
    bundle_record: manifest_mod.Bundle = {
        "id": bundle_id,
        "version": bundle.get("version", "1.0.0"),
        "installed_at": _now_iso(),
    }
    manifest = manifest_mod.add_bundle(manifest, bundle_record)

    components: list[dict[str, Any]] = bundle.get("components", [])

    for comp in components:
        comp_id: str = comp["id"]
        _validate_id(comp_id, "component")
        kind: str = comp["kind"]
        source: str = comp.get("source", "bundled")
        ref: str | None = comp.get("ref", None)

        # Idempotency: skip if already in manifest.
        if manifest_mod.is_installed(comp_id):
            print(f"[loadout] skip {comp_id!r} — already installed", file=sys.stderr)
            continue

        if kind == "plugin":
            _install_plugin(comp_id, source, ref, claude_home, dry_run)
            install_path = str(claude_home / "plugins" / comp_id)

        elif kind in ("skill", "agent"):
            if source == "bundled":
                warnings.warn(
                    f"[loadout] Component {comp_id!r} has source=bundled. "
                    "Bundled-source copy logic is not implemented in W2 — "
                    "it ships in W5. Component is recorded in the manifest for recovery.",
                    stacklevel=2,
                )
                print(
                    f"[loadout] NOTE: skill/agent '{comp_id}' recorded in manifest but "
                    "file copy is not implemented until Weekend 5.",
                    flush=True,
                )
                if dry_run:
                    print(
                        f"[dry-run] would install bundled {kind} {comp_id!r} "
                        f"into {claude_home / 'skills' / comp_id}"
                    )
                sub_dir = "agents" if kind == "agent" else "skills"
                install_path = str(claude_home / sub_dir / comp_id)
            else:
                # Non-bundled skill/agent (git-sourced); treat like plugin.
                _install_plugin(comp_id, source, ref, claude_home, dry_run)
                sub_dir = "agents" if kind == "agent" else "skills"
                install_path = str(claude_home / sub_dir / comp_id)

        elif kind in ("hook", "extra"):
            settings_additions = comp.get("settings_additions", {})
            if dry_run:
                print(
                    f"[dry-run] would call settings_merge.merge({claude_home!r}, "
                    f"additions={settings_additions!r})"
                )
            else:
                settings_merge.merge(claude_home, settings_additions)
            install_path = str(claude_home / "settings.json")

        else:
            # Unknown kind: fail loud per scope-lock rules.
            raise ValueError(
                f"[loadout] Unknown component kind {kind!r} for component {comp_id!r}. "
                "Valid kinds: plugin, skill, agent, hook, extra."
            )

        # Append to manifest regardless of dry_run so the manifest is the recovery log.
        component_record: manifest_mod.Component = {
            "kind": kind,
            "id": comp_id,
            "source": source,
            "ref": ref,
            "install_path": install_path,
            "installed_at": _now_iso(),
        }
        manifest = manifest_mod.add_component(manifest, component_record)
        print(f"[loadout] recorded {comp_id!r} in manifest", file=sys.stderr)

    return manifest


# ---------------------------------------------------------------------------
# Private installation helpers
# ---------------------------------------------------------------------------

def _resolve_settings_template(additions: dict, claude_home: Path) -> dict:
    """Deep-walk additions and replace {{LOADOUT_CLAUDE_HOME}} with claude_home.

    Backslashes in the resolved path are escaped for JSON-string safety
    (each ``\\`` becomes ``\\\\``).

    Pure function — no I/O.

    Parameters
    ----------
    additions:
        Parsed settings_additions dict (may be nested dicts/lists).
    claude_home:
        The resolved ``~/.claude`` directory Path.

    Returns
    -------
    dict
        A new dict with all placeholder strings resolved.
    """
    # Escape backslashes so the string is safe inside a JSON value.
    resolved_str = str(claude_home).replace("\\", "\\\\")

    def _walk(obj: Any) -> Any:
        if isinstance(obj, str):
            return obj.replace("{{LOADOUT_CLAUDE_HOME}}", resolved_str)
        if isinstance(obj, dict):
            return {k: _walk(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [_walk(item) for item in obj]
        return obj

    return _walk(additions)


def install_settings_additions(
    json_path: Path,
    claude_home: Path,
    manifest: dict[str, Any],
    dry_run: bool = False,
) -> dict[str, Any]:
    """Load a settings_additions.json, resolve {{LOADOUT_CLAUDE_HOME}}, and merge.

    Called by __main__.py when an extra (e.g. proactive) is enabled.  The JSON
    file may contain ``{{LOADOUT_CLAUDE_HOME}}`` placeholders which are replaced
    with the absolute path of *claude_home* before the merge, ensuring hook
    command strings contain real absolute paths (not ``%USERPROFILE%`` or any
    other shell-expanded variable that PowerShell's ``-File`` argument does not
    expand).

    Parameters
    ----------
    json_path:
        Path to the ``settings_additions.json`` template file (e.g.
        ``extras/proactive/settings_additions.json``).
    claude_home:
        The user's resolved ``~/.claude`` directory.
    manifest:
        In-memory manifest (unused for now but accepted for API consistency).
    dry_run:
        When True, print intended merge without executing.

    Returns
    -------
    dict
        The mutated manifest (unchanged by this function; returned for chaining).
    """
    if not json_path.exists():
        print(
            f"[loadout] settings_additions not found, skipping: {json_path}",
            file=sys.stderr,
        )
        return manifest

    import json as _json

    raw = _json.loads(json_path.read_text(encoding="utf-8"))
    resolved = _resolve_settings_template(raw, claude_home)

    if dry_run:
        print(
            f"[dry-run] would merge {json_path.name} into "
            f"{claude_home / 'settings.json'} with resolved LOADOUT_CLAUDE_HOME={claude_home}"
        )
    else:
        settings_merge.merge(claude_home, resolved)
        print(
            f"[loadout] merged {json_path.name} into settings.json",
            file=sys.stderr,
        )

    return manifest


def _install_plugin(
    comp_id: str,
    source: str,
    ref: str | None,
    claude_home: Path,
    dry_run: bool,
) -> None:
    """Git-clone a plugin from source into claude_home/plugins/<comp_id>.

    Parameters
    ----------
    comp_id:
        The plugin identifier (used as the clone target directory name).
    source:
        A ``git+https://...`` URL. The ``git+`` prefix is stripped before
        passing to ``git clone``.
    ref:
        Branch, tag, or commit to check out. Passed as ``--branch <ref>``.
        If None, git uses the remote's default branch.
    claude_home:
        User's ~/.claude directory.
    dry_run:
        When True, print the command only.

    Raises
    ------
    RuntimeError
        If git clone exits with a non-zero return code.
    """
    # Strip the "git+" scheme prefix that the manifest uses to signal git sources.
    git_url = source.removeprefix("git+")
    target_dir = claude_home / "plugins" / comp_id

    cmd = ["git", "clone", git_url]
    if ref is not None:
        cmd += ["--branch", ref]
    cmd.append(str(target_dir))

    if dry_run:
        print(f"[dry-run] {' '.join(cmd)}")
        return

    if target_dir.exists():
        print(
            f"[loadout] plugin directory already exists: {target_dir} — skipping clone",
            file=sys.stderr,
        )
        return

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(
            f"[loadout] git clone failed for {comp_id!r}:\n"
            f"  stdout: {result.stdout.strip()}\n"
            f"  stderr: {result.stderr.strip()}",
            file=sys.stderr,
        )
        raise RuntimeError(
            f"git clone failed for {comp_id!r} (exit code {result.returncode}). "
            "See stderr for details."
        )
    print(f"[loadout] cloned plugin {comp_id!r} -> {target_dir}", file=sys.stderr)
