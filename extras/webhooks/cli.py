"""
extras/webhooks/cli.py — Command-line interface for the webhook bridge.

Commands:
  send     — One-shot send (bypasses queue, calls adapter directly)
  enqueue  — Add a message to the persistent queue
  list     — Print recent queue entries
  daemon   — Run the queue processor in the foreground
  test     — Verify platform credentials

CONTRACT.md §20.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Optional

from installer._console import ensure_utf8_console
from installer._sanitize import sanitize_or_raise

from . import core
from .adapters import DiscordBridge, SMSBridge, TelegramBridge

_BRIDGES = {
    "telegram": TelegramBridge,
    "discord": DiscordBridge,
    "sms": SMSBridge,
}

TARGET_CHOICES = list(_BRIDGES)


def _cmd_send(args: argparse.Namespace) -> int:
    # CONTRACT §20: all webhook messages routed through sanitize_or_raise.
    # The `enqueue` path already calls it inside core.enqueue();
    # the one-shot send path must call it explicitly.
    try:
        sanitize_or_raise(args.message)
    except ValueError as exc:
        print(f"[loadout-webhooks] Error: {exc}", file=sys.stderr)
        return 1
    bridge = _BRIDGES[args.to]()
    result = bridge.send(args.message)
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok") else 1


def _cmd_enqueue(args: argparse.Namespace) -> int:
    try:
        entry = core.enqueue(args.to, args.message)
        print(json.dumps(entry, indent=2))
        return 0
    except ValueError as exc:
        print(f"[loadout-webhooks] Error: {exc}", file=sys.stderr)
        return 1


def _cmd_list(args: argparse.Namespace) -> int:
    limit = getattr(args, "limit", 20)
    messages = core.all_messages(limit=limit)
    if not messages:
        print("(queue is empty)")
        return 0
    for msg in messages:
        sent_label = "SENT" if msg.get("sent") else "PENDING"
        err = f" error={msg['error']!r}" if msg.get("error") else ""
        print(
            f"[{sent_label}] {msg['created_at']} → {msg['target']}: {msg['text'][:60]}{err}"
        )
    return 0


def _cmd_daemon(_args: argparse.Namespace) -> int:
    from .daemon import main as daemon_main
    daemon_main()
    return 0


def _cmd_test(args: argparse.Namespace) -> int:
    bridge = _BRIDGES[args.to]()
    result = bridge.test()
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok") else 1


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m extras.webhooks.cli",
        description="Loadout webhook bridge CLI",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    # send
    p_send = sub.add_parser("send", help="Send a message immediately (no queue)")
    p_send.add_argument("--to", required=True, choices=TARGET_CHOICES, metavar="PLATFORM")
    p_send.add_argument("--message", required=True, metavar="TEXT")

    # enqueue
    p_enq = sub.add_parser("enqueue", help="Add a message to the queue")
    p_enq.add_argument("--to", required=True, choices=TARGET_CHOICES, metavar="PLATFORM")
    p_enq.add_argument("--message", required=True, metavar="TEXT")

    # list
    p_list = sub.add_parser("list", help="Show recent queue entries")
    p_list.add_argument("--limit", type=int, default=20, metavar="N")

    # daemon
    sub.add_parser("daemon", help="Run the queue processor (foreground loop)")

    # test
    p_test = sub.add_parser("test", help="Test platform credentials")
    p_test.add_argument("--to", required=True, choices=TARGET_CHOICES, metavar="PLATFORM")

    args = parser.parse_args(argv if argv is not None else None)
    ensure_utf8_console()

    dispatch = {
        "send": _cmd_send,
        "enqueue": _cmd_enqueue,
        "list": _cmd_list,
        "daemon": _cmd_daemon,
        "test": _cmd_test,
    }
    return dispatch[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
