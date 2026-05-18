"""
installer/_console.py — Force stdout/stderr to UTF-8 on Windows.

Windows consoles default to cp1252, which crashes on the ✓/✗/→/—/box-drawing
characters the wizard and lifecycle scripts emit. Python 3.7+ exposes
``TextIOWrapper.reconfigure`` which lets us switch encoding at runtime.

Every loadout entry point (`installer.__main__`, `installer.lifecycle.update`,
`uninstall`, `doctor`) calls `ensure_utf8_console()` as the first line of `main()`
so that user-facing print() never crashes on a default Windows code page.

Safe under pytest capture, redirection, and pipes — the try/except swallows
``AttributeError`` (e.g. when sys.stdout has been replaced by something that
doesn't expose reconfigure) and ``OSError`` (rare, but possible on some
embedded interpreters).
"""
from __future__ import annotations

import sys


def ensure_utf8_console() -> None:
    """Reconfigure sys.stdout / sys.stderr to UTF-8 with replacement errors.

    Idempotent: safe to call multiple times. Silent no-op on environments
    that don't support reconfigure (older Pythons, pytest capture, etc.).
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            # AttributeError: stream isn't a TextIOWrapper (pytest capture, etc.)
            # OSError: rare encoding-switch failure; not worth crashing over
            pass
