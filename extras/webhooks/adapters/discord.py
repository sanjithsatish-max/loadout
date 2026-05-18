"""
extras/webhooks/adapters/discord.py — Discord webhook bridge.

Required env vars:
  DISCORD_WEBHOOK_URL — Full Discord webhook URL

Uses stdlib urllib only. CONTRACT.md §20.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .base import Bridge


class DiscordBridge(Bridge):
    target = "discord"
    max_length = 2000

    def send(self, text: str) -> dict:
        url = os.environ.get("DISCORD_WEBHOOK_URL")
        if not url:
            return {
                "ok": False,
                "message": "Missing DISCORD_WEBHOOK_URL env var",
                "platform_response": None,
            }
        body = json.dumps({"content": self._truncate(text)}).encode("utf-8")
        req = urllib.request.Request(
            url, data=body, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                # Discord returns 204 No Content on success
                status = resp.status
                try:
                    data = json.loads(resp.read().decode("utf-8"))
                except Exception:  # noqa: BLE001
                    data = {}
                return {
                    "ok": status in (200, 204),
                    "message": "sent",
                    "platform_response": data,
                }
        except urllib.error.HTTPError as exc:
            return {
                "ok": False,
                "message": f"HTTP {exc.code}: {exc.reason}",
                "platform_response": None,
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "message": f"send failed: {exc}",
                "platform_response": None,
            }

    def test(self) -> dict:
        """Send an empty GET-equivalent: just check if the URL is reachable."""
        url = os.environ.get("DISCORD_WEBHOOK_URL")
        if not url:
            return {"ok": False, "message": "Missing DISCORD_WEBHOOK_URL env var"}
        # Discord webhooks: GET the URL returns webhook metadata
        req = urllib.request.Request(url)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                channel = data.get("channel_id", "?")
                return {"ok": True, "message": f"Discord webhook OK, channel {channel}"}
        except urllib.error.HTTPError as exc:
            return {"ok": False, "message": f"HTTP {exc.code}: {exc.reason}"}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "message": f"test failed: {exc}"}

    @classmethod
    def credentials_required(cls) -> list[str]:
        return ["DISCORD_WEBHOOK_URL"]

    @classmethod
    def credentials_help(cls) -> str:
        return (
            "1. In Discord, go to Server Settings → Integrations → Webhooks.\n"
            "2. Create a new webhook and copy the URL.\n"
            "3. Export as DISCORD_WEBHOOK_URL before starting the daemon."
        )
