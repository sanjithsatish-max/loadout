"""
extras/crossai/adapters/base.py — Adapter ABC.

All concrete adapters must implement authenticate(), push(), and
test_connection(). Adapters are stateless beyond configuration.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class Adapter(ABC):
    """Base class for all cross-AI memory adapters."""

    target: str = ""  # subclass sets this to "chatgpt", "gemini", etc.

    @abstractmethod
    def authenticate(self) -> bool:
        """Verify credentials are available/valid.

        Returns True if the adapter can proceed with a push.
        Returns False if required credentials are missing.
        """
        ...

    @abstractmethod
    def push(self, nodes: list[dict]) -> dict:
        """Export *nodes* to the target AI assistant.

        Returns a dict with keys:
            accepted   int  — number of nodes exported/accepted
            rejected   int  — number of nodes skipped
            message    str  — human-readable result summary
            export_path str | None — path to written export file, if any
        """
        ...

    @abstractmethod
    def test_connection(self) -> dict:
        """Probe connectivity/credentials without side effects.

        Returns a dict with keys:
            ok      bool — True if reachable/authenticated
            message str  — human-readable status
        """
        ...

    @classmethod
    @abstractmethod
    def credentials_help(cls) -> str:
        """Return a human-readable string explaining how to set up credentials."""
        ...
