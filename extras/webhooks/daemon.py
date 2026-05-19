"""
extras/webhooks/daemon.py — Queue processor.

Polls ~/.claude/loadout/webhooks/queue.jsonl every N seconds and dispatches
pending entries to their target bridges. Logs outcomes via core.mark_sent.

CONTRACT.md §20.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Optional

import yaml

from installer._console import ensure_utf8_console

from . import core
from .adapters import DiscordBridge, SMSBridge, TelegramBridge
from .adapters.base import Bridge

_ADAPTERS: dict[str, type[Bridge]] = {
    "telegram": TelegramBridge,
    "discord": DiscordBridge,
    "sms": SMSBridge,
}

_DEFAULT_INTERVAL = 30  # seconds
_DEFAULT_MAX_PER_CYCLE = 50  # see review #5 W3 — avoid O(N²) queue rewrites


def run_one_cycle(max_per_cycle: int | None = None) -> dict:
    """Poll the queue once and dispatch up to *max_per_cycle* pending entries.

    Returns
    -------
    dict with keys processed, sent, failed.

    The cap protects against a queue with thousands of entries: each
    ``mark_sent`` call rewrites the JSONL file, so dispatching N entries is
    O(N²) I/O. The cap defers excess entries to the next cycle.
    Remaining entries process on subsequent cycles.
    """
    if max_per_cycle is None:
        max_per_cycle = _DEFAULT_MAX_PER_CYCLE
    counts = {"processed": 0, "sent": 0, "failed": 0}
    pending = core.pending()[:max_per_cycle]
    batch: list[tuple[str, "Optional[str]"]] = []
    for msg in pending:
        target = msg.get("target")
        bridge_cls = _ADAPTERS.get(target)
        if bridge_cls is None:
            batch.append((msg["id"], f"unknown target {target!r}"))
            counts["processed"] += 1
            counts["failed"] += 1
            continue
        bridge = bridge_cls()
        result = bridge.send(msg.get("text", ""))
        counts["processed"] += 1
        if result.get("ok"):
            batch.append((msg["id"], None))
            counts["sent"] += 1
        else:
            batch.append((msg["id"], result.get("message", "unknown error")))
            counts["failed"] += 1
    core.mark_sent_batch(batch)
    return counts


def main(argv: list[str] | None = None) -> int:
    """Foreground daemon loop.

    Reads ~/.claude/loadout/webhooks/daemon_config.yaml for:
      interval        — seconds between polls (default 30)
      max_per_cycle   — cap on dispatches per cycle (default 50)

    Falls back to defaults on missing/invalid config.
    """
    ensure_utf8_console()
    interval, max_per_cycle = _load_config()
    print(
        f"[loadout] webhooks daemon starting "
        f"(poll every {interval}s, max {max_per_cycle}/cycle) — Ctrl-C to stop"
    )
    try:
        while True:
            counts = run_one_cycle(max_per_cycle=max_per_cycle)
            if counts["processed"] > 0:
                print(
                    f"[loadout] cycle: processed={counts['processed']} "
                    f"sent={counts['sent']} failed={counts['failed']}",
                    flush=True,
                )
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\n[loadout] webhooks daemon stopped.")
        return 0


def _load_config() -> tuple[int, int]:
    """Read ~/.claude/loadout/webhooks/daemon_config.yaml.
    Returns (interval, max_per_cycle). Fallback to defaults on error."""
    try:
        path = Path.home() / ".claude" / "loadout" / "webhooks" / "daemon_config.yaml"
        if not path.exists():
            return _DEFAULT_INTERVAL, _DEFAULT_MAX_PER_CYCLE
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(data, dict):
            return _DEFAULT_INTERVAL, _DEFAULT_MAX_PER_CYCLE
        interval = int(data.get("interval", _DEFAULT_INTERVAL))
        max_per_cycle = int(data.get("max_per_cycle", _DEFAULT_MAX_PER_CYCLE))
        if interval < 1:
            interval = _DEFAULT_INTERVAL
        if max_per_cycle < 1:
            max_per_cycle = _DEFAULT_MAX_PER_CYCLE
        return interval, max_per_cycle
    except Exception as exc:  # noqa: BLE001
        print(
            f"[loadout] WARNING: could not read daemon config: {exc}",
            file=sys.stderr,
        )
        return _DEFAULT_INTERVAL, _DEFAULT_MAX_PER_CYCLE


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
