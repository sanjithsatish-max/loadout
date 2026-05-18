"""
extras/dashboard/server.py — Entry point for the Loadout dashboard server.

Usage:
    python -m extras.dashboard.server

Binds to 127.0.0.1 (local-only) on port 8770.
"""

from __future__ import annotations


def main() -> None:
    """Start the Uvicorn server."""
    try:
        import uvicorn
    except ImportError as exc:
        raise ImportError(
            "uvicorn is required to run the dashboard server. "
            "Install it with: pip install uvicorn"
        ) from exc

    from .app import create_app

    uvicorn.run(create_app(), host="127.0.0.1", port=8770, log_level="info")


if __name__ == "__main__":
    main()
