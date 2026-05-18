"""
extras/dashboard — Loadout read-only dashboard (W3).

Importable without FastAPI installed; FastAPI is only required when
create_app() is actually called (e.g. by server.py).
"""

from __future__ import annotations


def create_app():
    """Lazy factory: imports FastAPI only when called."""
    from .app import create_app as _impl

    return _impl()


__all__ = ["create_app"]
