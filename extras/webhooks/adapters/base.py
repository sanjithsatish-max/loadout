"""
extras/webhooks/adapters/base.py — Abstract base class for webhook bridges.

CONTRACT.md §20.
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class Bridge(ABC):
    """Abstract bridge: every platform adapter must implement this interface."""

    target: str = ""
    max_length: int = 0  # 0 = no limit

    @abstractmethod
    def send(self, text: str) -> dict:
        """Send *text* to the platform.

        Returns
        -------
        dict with keys:
            ok (bool): True if the send succeeded.
            message (str): Human-readable status.
            platform_response (dict | None): Raw platform JSON response.
        """

    @abstractmethod
    def test(self) -> dict:
        """Lightweight connectivity check.

        Returns
        -------
        dict with keys:
            ok (bool): True if credentials are valid and platform reachable.
            message (str): Human-readable status.
        """

    @classmethod
    @abstractmethod
    def credentials_required(cls) -> list[str]:
        """Return the list of env var names required by this bridge."""

    @classmethod
    @abstractmethod
    def credentials_help(cls) -> str:
        """Return a human-readable guide for obtaining and setting credentials."""

    def _truncate(self, text: str) -> str:
        """Truncate *text* to max_length, appending an ellipsis if needed."""
        if self.max_length and len(text) > self.max_length:
            return text[: self.max_length - 1] + "…"
        return text
