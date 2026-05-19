"""
extras/crossai/cli.py — Command-line interface for cross-AI memory adapters.

Commands:
    sync         — Filter Superbrain nodes per policy and push to a target adapter
    list-targets — List available adapter targets
    test         — Probe an adapter's connection/credentials
    show-policy  — Print the active share policy for a target
    edit-policy  — Open the share policy YAML in $EDITOR

CONTRACT.md §19.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from installer._console import ensure_utf8_console

from . import core
from .adapters import (
    Adapter,
    ChatGPTAdapter,
    CodexAdapter,
    GeminiAdapter,
    GrokAdapter,
)

_ADAPTERS: dict[str, type[Adapter]] = {
    "chatgpt": ChatGPTAdapter,
    "gemini": GeminiAdapter,
    "codex": CodexAdapter,
    "grok": GrokAdapter,
}

_VALID_TARGETS = sorted(_ADAPTERS.keys())


def _list_superbrain_nodes(limit: int = 10000) -> list[dict]:
    """Defer the dashboard import so crossai works without the dashboard tab."""
    try:
        from extras.dashboard.readers import list_superbrain
        return list_superbrain(domain=None, type_=None, limit=limit)
    except Exception as exc:  # noqa: BLE001
        print(
            f"[crossai] WARNING: could not enumerate Superbrain nodes: {exc}",
            file=sys.stderr,
        )
        return []


def _do_sync(target: str, dry_run: bool) -> int:
    policy = core.load_policy(target)
    # Fetch ~3× the cap to allow for post-filter attrition (domain/type/recency/tags).
    fetch_limit = max(policy.max_nodes_per_sync * 3, 10)
    all_nodes = _list_superbrain_nodes(limit=fetch_limit)
    filtered = core.filter_nodes(policy, all_nodes)

    if dry_run:
        print(f"[crossai] DRY RUN — would export {len(filtered)} node(s) to {target}.")
        for n in filtered:
            print(f"  - {n.get('id', '?')} [{n.get('type', '')}] ({n.get('domain', '')})")
        return 0

    adapter = _ADAPTERS[target]()
    if not adapter.authenticate():
        print(adapter.credentials_help(), file=sys.stderr)
        core.log_sync(target, 0, success=False, message="authentication failed")
        return 1

    result = adapter.push(filtered)
    print(result["message"])
    core.log_sync(
        target,
        count=result.get("accepted", 0),
        success=True,
        message=result.get("message", ""),
    )
    return 0


def _do_test(target: str) -> int:
    adapter = _ADAPTERS[target]()
    result = adapter.test_connection()
    print(result["message"])
    return 0 if result.get("ok") else 1


def _do_show_policy(target: str) -> int:
    policy = core.load_policy(target)
    print(f"target:              {policy.target}")
    print(f"domains:             {policy.domains or '[all]'}")
    print(f"types:               {policy.types or '[all]'}")
    print(f"max_recency_days:    {policy.max_recency_days}")
    print(f"exclude_tags:        {policy.exclude_tags}")
    print(f"max_nodes_per_sync:  {policy.max_nodes_per_sync}")
    return 0


def _do_edit_policy(target: str) -> int:
    path = core.policy_path(target)
    if not path.exists():
        core.save_policy(core.SharePolicy(target=target))
        print(f"[crossai] created default policy at {path}")
    editor = os.environ.get("EDITOR") or ("notepad" if os.name == "nt" else "nano")
    try:
        subprocess.run([editor, str(path)], check=False)
    except FileNotFoundError:
        print(
            f"[crossai] could not launch editor {editor!r}. "
            f"Edit {path} manually.",
            file=sys.stderr,
        )
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ensure_utf8_console()

    parser = argparse.ArgumentParser(
        prog="python -m extras.crossai.cli",
        description="Loadout cross-AI memory adapter CLI.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_sync = sub.add_parser("sync", help="Export Superbrain nodes to a target")
    p_sync.add_argument("--target", required=True, choices=_VALID_TARGETS)
    p_sync.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be exported without writing files.",
    )

    sub.add_parser("list-targets", help="List available adapter targets")

    p_test = sub.add_parser("test", help="Probe an adapter's connection")
    p_test.add_argument("--target", required=True, choices=_VALID_TARGETS)

    p_show = sub.add_parser("show-policy", help="Print active share policy")
    p_show.add_argument("--target", required=True, choices=_VALID_TARGETS)

    p_edit = sub.add_parser("edit-policy", help="Open share policy in $EDITOR")
    p_edit.add_argument("--target", required=True, choices=_VALID_TARGETS)

    args = parser.parse_args(argv if argv is not None else None)

    if args.cmd == "sync":
        return _do_sync(args.target, args.dry_run)
    if args.cmd == "list-targets":
        print(", ".join(_VALID_TARGETS))
        return 0
    if args.cmd == "test":
        return _do_test(args.target)
    if args.cmd == "show-policy":
        return _do_show_policy(args.target)
    if args.cmd == "edit-policy":
        return _do_edit_policy(args.target)

    parser.error(f"unknown command: {args.cmd}")
    return 2  # unreachable


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
