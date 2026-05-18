"""
extras/webhooks/adapters/sms.py — Twilio SMS bridge.

Required env vars:
  TWILIO_ACCOUNT_SID — Twilio Account SID
  TWILIO_AUTH_TOKEN  — Twilio Auth Token
  TWILIO_FROM        — Sender number (E.164, e.g. +15005550006)
  TWILIO_TO          — Recipient number (E.164)

Uses stdlib urllib + base64 only. CONTRACT.md §20.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from .base import Bridge


class SMSBridge(Bridge):
    target = "sms"
    max_length = 1600

    def _basic_auth_header(self, sid: str, token: str) -> str:
        credentials = base64.b64encode(f"{sid}:{token}".encode()).decode()
        return f"Basic {credentials}"

    def send(self, text: str) -> dict:
        sid = os.environ.get("TWILIO_ACCOUNT_SID")
        token = os.environ.get("TWILIO_AUTH_TOKEN")
        from_ = os.environ.get("TWILIO_FROM")
        to = os.environ.get("TWILIO_TO")
        if not all([sid, token, from_, to]):
            missing_names = [
                k
                for v, k in [
                    (sid, "TWILIO_ACCOUNT_SID"),
                    (token, "TWILIO_AUTH_TOKEN"),
                    (from_, "TWILIO_FROM"),
                    (to, "TWILIO_TO"),
                ]
                if not v
            ]
            return {
                "ok": False,
                "message": f"Missing env vars: {', '.join(missing_names)}",
                "platform_response": None,
            }

        url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
        form_data = urllib.parse.urlencode(
            {"From": from_, "To": to, "Body": self._truncate(text)}
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=form_data,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": self._basic_auth_header(sid, token),
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                ok = data.get("status") not in ("failed", "undelivered")
                return {
                    "ok": ok,
                    "message": "sent" if ok else data.get("error_message", "unknown"),
                    "platform_response": data,
                }
        except urllib.error.HTTPError as exc:
            try:
                err_body = json.loads(exc.read().decode("utf-8"))
            except Exception:  # noqa: BLE001
                err_body = None
            return {
                "ok": False,
                "message": f"HTTP {exc.code}: {exc.reason}",
                "platform_response": err_body,
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "message": f"send failed: {exc}",
                "platform_response": None,
            }

    def test(self) -> dict:
        """Verify credentials by fetching account info (no SMS sent)."""
        sid = os.environ.get("TWILIO_ACCOUNT_SID")
        token = os.environ.get("TWILIO_AUTH_TOKEN")
        if not sid or not token:
            return {
                "ok": False,
                "message": "Missing TWILIO_ACCOUNT_SID or TWILIO_AUTH_TOKEN env var",
            }
        url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}.json"
        req = urllib.request.Request(
            url,
            headers={"Authorization": self._basic_auth_header(sid, token)},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                friendly = data.get("friendly_name", sid)
                return {"ok": True, "message": f"Twilio account OK: {friendly}"}
        except urllib.error.HTTPError as exc:
            return {"ok": False, "message": f"HTTP {exc.code}: {exc.reason}"}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "message": f"test failed: {exc}"}

    @classmethod
    def credentials_required(cls) -> list[str]:
        return ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM", "TWILIO_TO"]

    @classmethod
    def credentials_help(cls) -> str:
        return (
            "1. Create a Twilio account at https://twilio.com and obtain your Account SID + Auth Token.\n"
            "2. Purchase or use a trial phone number as TWILIO_FROM.\n"
            "3. Set TWILIO_TO to the recipient number in E.164 format (+1XXXXXXXXXX).\n"
            "4. Export all four env vars before starting the daemon."
        )
