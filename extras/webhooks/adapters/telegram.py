"""
extras/webhooks/adapters/telegram.py — Telegram Bot API bridge.

Required env vars:
  TELEGRAM_BOT_TOKEN  — Bot token from @BotFather
  TELEGRAM_CHAT_ID    — Target chat / channel ID

Uses stdlib urllib only. CONTRACT.md §20.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .base import Bridge


class TelegramBridge(Bridge):
    target = "telegram"
    max_length = 4096

    def send(self, text: str) -> dict:
        token = os.environ.get("TELEGRAM_BOT_TOKEN")
        chat_id = os.environ.get("TELEGRAM_CHAT_ID")
        if not token or not chat_id:
            return {
                "ok": False,
                "message": "Missing TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID env var",
                "platform_response": None,
            }
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        body = json.dumps({"chat_id": chat_id, "text": self._truncate(text)}).encode(
            "utf-8"
        )
        req = urllib.request.Request(
            url, data=body, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return {
                    "ok": data.get("ok", False),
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
        """Call getMe to verify the bot token is valid."""
        token = os.environ.get("TELEGRAM_BOT_TOKEN")
        if not token:
            return {"ok": False, "message": "Missing TELEGRAM_BOT_TOKEN env var"}
        url = f"https://api.telegram.org/bot{token}/getMe"
        req = urllib.request.Request(url)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if data.get("ok"):
                    username = data.get("result", {}).get("username", "?")
                    return {"ok": True, "message": f"Connected as @{username}"}
                return {"ok": False, "message": f"Telegram error: {data}"}
        except urllib.error.HTTPError as exc:
            return {"ok": False, "message": f"HTTP {exc.code}: {exc.reason}"}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "message": f"test failed: {exc}"}

    @classmethod
    def credentials_required(cls) -> list[str]:
        return ["TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"]

    @classmethod
    def credentials_help(cls) -> str:
        return (
            "1. Message @BotFather on Telegram and create a bot to get TELEGRAM_BOT_TOKEN.\n"
            "2. Send a message to your bot, then visit "
            "https://api.telegram.org/bot<TOKEN>/getUpdates to find your TELEGRAM_CHAT_ID.\n"
            "3. Export both as environment variables before starting the daemon."
        )
