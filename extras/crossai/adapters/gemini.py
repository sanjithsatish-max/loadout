"""
extras/crossai/adapters/gemini.py — Google Gemini system_instruction adapter.

Generates a memory-augmented system instruction the user pastes into Gemini
chat or their API client's system_instruction field.

Optional: set GEMINI_API_KEY for live test_connection() validation.
"""

from __future__ import annotations

import os
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone

from extras.crossai.adapters.base import Adapter
from extras.crossai.core import export_dir

_GEMINI_KEY_ENV = "GEMINI_API_KEY"
# Per review #5 W1: key is passed via Authorization header, NOT URL query string,
# so it doesn't leak via proxy logs / observability tooling.
_GEMINI_TEST_URL = "https://generativelanguage.googleapis.com/v1beta/models"
_TIMEOUT = 10  # seconds


class GeminiAdapter(Adapter):
    target = "gemini"

    def authenticate(self) -> bool:
        """Returns True always — GEMINI_API_KEY is optional in v2.

        The adapter works without a key (manual-paste mode). With a key,
        test_connection() performs a live API ping.
        """
        return True

    def push(self, nodes: list[dict]) -> dict:
        """Write a Gemini system_instruction .txt file to exports/.

        The user pastes this text into Gemini's system_instruction field
        (API) or the Custom Instructions panel (Gemini Advanced).
        """
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        path = export_dir() / f"gemini-system-instruction-{ts}.txt"

        lines: list[str] = [
            "# Loadout Memory Export — Gemini system_instruction",
            f"# Exported: {ts} UTC",
            "# Paste this block into your system_instruction field.",
            "",
            "You have access to the following memory nodes from my personal knowledge graph:",
            "",
        ]
        for node in nodes:
            node_id = node.get("id", "unknown")
            node_type = node.get("type", "")
            node_domain = node.get("domain", "")
            summary = node.get("summary", "")
            header_parts = [str(node_id)]
            if node_type:
                header_parts.append(f"[{node_type}]")
            if node_domain:
                header_parts.append(f"({node_domain})")
            lines.append(f"- {' '.join(header_parts)}: {summary}")

        lines.append("")
        lines.append("Use these memories when answering questions about me.")
        content = "\n".join(lines)

        parent = path.parent
        parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=parent, prefix=".gemini-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(content)
            os.replace(tmp, path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

        return {
            "accepted": len(nodes),
            "rejected": 0,
            "message": (
                f"Exported {len(nodes)} node(s) to {path}. "
                "Paste contents into your Gemini system_instruction field."
            ),
            "export_path": str(path),
        }

    def test_connection(self) -> dict:
        """Ping the Gemini API if GEMINI_API_KEY is set, else return static OK."""
        key = os.environ.get(_GEMINI_KEY_ENV, "").strip()
        if not key:
            return {
                "ok": True,
                "message": (
                    f"No {_GEMINI_KEY_ENV} set — using manual-paste mode. "
                    "Set the env var to enable live API validation."
                ),
            }

        req = urllib.request.Request(
            _GEMINI_TEST_URL,
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {key}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
                status = resp.status
                # Drain the body so the connection returns to the pool promptly
                # (review #5 nit N3). Non-fatal if read isn't available.
                try:
                    resp.read()
                except (AttributeError, OSError):
                    pass
            if status == 200:
                return {"ok": True, "message": "Gemini API reachable — key is valid."}
            return {"ok": False, "message": f"Gemini API returned HTTP {status}."}
        except urllib.error.HTTPError as exc:
            return {
                "ok": False,
                "message": f"Gemini API error: HTTP {exc.code} {exc.reason}",
            }
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "message": f"Gemini API unreachable: {exc}"}

    @classmethod
    def credentials_help(cls) -> str:
        return (
            f"Set {_GEMINI_KEY_ENV} in your environment for live API validation. "
            "Without it, the adapter exports a system_instruction file for manual use. "
            "Get a key at aistudio.google.com/app/apikey."
        )
