"""installer/lifecycle/uninstall.py — Remove Loadout from ~/.claude.

Usage
-----
    python -m installer.lifecycle.uninstall [--force | -y]

CONTRACT.md §12: uninstall.py contract.

Safety obligations
------------------
- Never deletes anything outside claude_home/loadout/ and listed install_path dirs.
- Never deletes the settings backup file.
- Refuses if claude_home resolves outside Path.home() (anti-symlink-escape).
"""

from __future__ import annotations

import argparse
import shutil
import stat
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Safety helpers
# ---------------------------------------------------------------------------

def _is_relative_to(child: Path, parent: Path) -> bool:
    """Python 3.9+ has Path.is_relative_to; provide compat shim."""
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def _force_remove_readonly(func, path, exc_info):
    """rmtree onerror handler — chmod to remove read-only attr then retry."""
    try:
        Path(path).chmod(stat.S_IWRITE)
        func(path)
    except OSError:
        pass  # If it still fails, the outer try/except logs it


def _safe_rmtree(path: Path, label: str) -> None:
    """Remove a directory tree, logging on error but not raising."""
    try:
        shutil.rmtree(path, onerror=_force_remove_readonly)
        print(f"[loadout] removed {label}: {path}")
    except OSError as exc:
        print(f"[loadout] WARNING: could not remove {label} {path}: {exc}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def main(force: bool = False, argv: list[str] | None = None) -> int:
    """Remove the Loadout installation.

    Parameters
    ----------
    force:
        Skip the y/N confirmation prompt (useful for tests).
    argv:
        Argument list; defaults to sys.argv if None.

    Returns
    -------
    int
        0 on success or no-op, 1 if a safety check fails.
    """
    from .._console import ensure_utf8_console
    ensure_utf8_console()
    parser = argparse.ArgumentParser(
        prog="python -m installer.lifecycle.uninstall",
        description="Remove Loadout from ~/.claude.",
    )
    parser.add_argument(
        "--force", "-y",
        action="store_true",
        default=force,
        help="Skip confirmation prompt.",
    )
    args = parser.parse_args(argv if argv is not None else [])
    force = args.force

    from installer import manifest as manifest_mod

    manifest = manifest_mod.load()
    if manifest is None:
        print("[loadout] not installed — nothing to do.")
        return 0

    if not force:
        answer = input(
            "This will remove Loadout files from ~/.claude. Continue? [y/N] "
        ).strip().lower()
        if answer != "y":
            print("[loadout] Uninstall cancelled.")
            return 0

    # ------------------------------------------------------------------
    # Anti-symlink-escape: claude_home must sit under the real home dir.
    # ------------------------------------------------------------------
    claude_home = Path(manifest["claude_home"]).resolve()
    user_home = Path.home().resolve()

    if not _is_relative_to(claude_home, user_home):
        print(
            f"[loadout] REFUSED: claude_home {claude_home} is not under your home "
            f"directory {user_home}. Aborting for safety.",
            file=sys.stderr,
        )
        return 1

    # ------------------------------------------------------------------
    # Restore settings backup if it exists (do NOT delete the backup).
    # ------------------------------------------------------------------
    backup_path_str = manifest.get("settings_backup")
    settings_json = claude_home / "settings.json"

    if backup_path_str:
        backup_path = Path(backup_path_str)
        if backup_path.exists():
            import shutil as _shutil
            _shutil.copy2(backup_path, settings_json)
            print(f"[loadout] restored settings.json from backup: {backup_path}")
        else:
            print(
                f"[loadout] NOTE: settings backup not found at {backup_path} — "
                "skipping restore.",
                file=sys.stderr,
            )
    else:
        print("[loadout] NOTE: no settings backup recorded — skipping restore.")

    # ------------------------------------------------------------------
    # Remove the loadout directory tree (manifest, checkin_queue, persona).
    # ------------------------------------------------------------------
    loadout_dir = claude_home / "loadout"
    if loadout_dir.exists():
        _safe_rmtree(loadout_dir, "loadout dir")
    else:
        print(f"[loadout] loadout dir not found at {loadout_dir} — skipping.")

    # ------------------------------------------------------------------
    # Remove each plugin listed in the manifest.
    # ------------------------------------------------------------------
    plugins_root = claude_home / "plugins"
    components = manifest.get("components", [])
    removed_plugins = 0
    errors = 0

    for comp in components:
        if comp.get("kind") != "plugin":
            continue

        install_path_str = comp.get("install_path", "")
        if not install_path_str:
            print(
                f"[loadout] WARNING: plugin {comp.get('id')!r} has no install_path — skipping.",
                file=sys.stderr,
            )
            continue

        install_path = Path(install_path_str).resolve()

        # Safety check: plugin install_path must be under claude_home/plugins/
        if not _is_relative_to(install_path, plugins_root.resolve()):
            print(
                f"[loadout] SKIPPED: plugin path {install_path} is not under "
                f"{plugins_root} — refusing to delete.",
                file=sys.stderr,
            )
            continue

        # Safety check: refuse to delete plugins_root itself
        if install_path == plugins_root.resolve():
            print(
                "[loadout] SKIPPED: refusing to delete plugins root itself.",
                file=sys.stderr,
            )
            errors += 1
            continue

        if install_path.exists():
            _safe_rmtree(install_path, f"plugin {comp.get('id')!r}")
            removed_plugins += 1

    print(
        f"[loadout] Uninstall complete. "
        f"Removed loadout dir + {removed_plugins} plugin dir(s)."
    )
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
