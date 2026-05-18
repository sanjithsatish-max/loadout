"""installer/lifecycle/update.py — Refresh git-installed plugins.

Usage
-----
    python -m installer.lifecycle.update [--dry-run]

CONTRACT.md §12: update.py contract.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _now_z() -> str:
    """Return current UTC timestamp as ISO 8601 with Z."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _git(*args: str, cwd: Path, timeout: int = 60) -> subprocess.CompletedProcess:
    """Run a git subcommand; always uses explicit list args, never shell=True."""
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    """Update all git-sourced plugins recorded in the manifest.

    Returns
    -------
    int
        0 if all plugins updated successfully, 1 if any errors occurred.
    """
    from .._console import ensure_utf8_console
    ensure_utf8_console()
    parser = argparse.ArgumentParser(
        prog="python -m installer.lifecycle.update",
        description="Refresh git-installed Loadout plugins to their pinned ref.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would happen without running git commands.",
    )
    args = parser.parse_args(argv)
    dry_run: bool = args.dry_run

    # Deferred import so the module is importable without side effects.
    from installer import manifest as manifest_mod

    manifest = manifest_mod.load()
    if manifest is None:
        print(
            "[loadout] ERROR: No manifest found. Run the installer first.",
            file=sys.stderr,
        )
        return 1

    components = manifest.get("components", [])
    git_plugins = [
        c for c in components
        if c.get("kind") == "plugin" and c.get("source", "").startswith("git+")
    ]
    skipped = len(components) - len(git_plugins)  # non-git components are skipped

    updated = 0
    errors = 0

    for comp in git_plugins:
        comp_id = comp["id"]
        ref = comp.get("ref") or "main"
        install_path_str = comp.get("install_path", "")

        if not install_path_str:
            print(
                f"[loadout] WARNING: plugin {comp_id!r} has no install_path — skipping.",
                file=sys.stderr,
            )
            errors += 1
            continue

        install_path = Path(install_path_str)
        if not install_path.exists():
            print(
                f"[loadout] WARN: install_path missing for {comp_id!r} — skipping update for this component (run doctor for details)",
                file=sys.stderr,
            )
            skipped += 1
            continue

        if dry_run:
            print(f"[dry-run] git -C {install_path} fetch --quiet")
            print(f"[dry-run] git -C {install_path} checkout {ref}")
            if ref in ("main", "master"):
                print(f"[dry-run] git -C {install_path} pull --ff-only")
            updated += 1
            continue

        # Fetch
        try:
            fetch_result = _git("fetch", "--quiet", cwd=install_path, timeout=60)
        except subprocess.TimeoutExpired:
            print(f"[loadout] ERROR: git fetch timed out for {comp_id!r}", file=sys.stderr)
            errors += 1
            continue
        if fetch_result.returncode != 0:
            print(
                f"[loadout] ERROR: git fetch failed for {comp_id!r}: "
                f"{fetch_result.stderr.strip()}",
                file=sys.stderr,
            )
            errors += 1
            continue

        # Checkout the pinned ref
        try:
            checkout_result = _git("checkout", ref, cwd=install_path, timeout=30)
        except subprocess.TimeoutExpired:
            print(f"[loadout] ERROR: git checkout timed out for {comp_id!r}", file=sys.stderr)
            errors += 1
            continue
        if checkout_result.returncode != 0:
            print(
                f"[loadout] ERROR: git checkout {ref!r} failed for {comp_id!r}: "
                f"{checkout_result.stderr.strip()}",
                file=sys.stderr,
            )
            errors += 1
            continue

        # If ref is a tracking branch, also pull
        if ref in ("main", "master"):
            try:
                pull_result = _git("pull", "--ff-only", cwd=install_path, timeout=60)
            except subprocess.TimeoutExpired:
                print(f"[loadout] ERROR: git pull timed out for {comp_id!r}", file=sys.stderr)
                errors += 1
                continue
            if pull_result.returncode != 0:
                print(
                    f"[loadout] ERROR: git pull --ff-only failed for {comp_id!r}: "
                    f"{pull_result.stderr.strip()}",
                    file=sys.stderr,
                )
                errors += 1
                continue

        # Advance installed_at timestamp
        comp["installed_at"] = _now_z()
        updated += 1
        print(f"[loadout] updated plugin {comp_id!r} @ {ref}")

    if not dry_run:
        manifest_mod.save(manifest)

    print(
        f"Updated {updated} plugin(s), skipped {skipped} (not git), {errors} error(s)."
    )
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
