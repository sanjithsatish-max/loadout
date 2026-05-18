"""
extras/crossai/adapters/chatgpt.py — ChatGPT Custom GPT Knowledge adapter.

v2 uses manual-upload mode: nodes are written to a JSON file the user
uploads to their Custom GPT's Knowledge panel. No credentials required.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone

from extras.crossai.adapters.base import Adapter
from extras.crossai.core import export_dir


class ChatGPTAdapter(Adapter):
    target = "chatgpt"

    def authenticate(self) -> bool:
        """No credentials required for manual-upload mode in v2."""
        return True

    def push(self, nodes: list[dict]) -> dict:
        """Write nodes as a JSON blob to the exports directory.

        The user uploads the resulting file to their Custom GPT's Knowledge panel.
        """
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        path = export_dir() / f"chatgpt-{ts}.json"
        payload = {
            "format": "loadout-crossai-v1",
            "target": "chatgpt",
            "exported_at": ts,
            "nodes": nodes,
        }
        content = json.dumps(payload, indent=2, ensure_ascii=False)

        # Atomic write
        parent = path.parent
        parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=parent, prefix=".chatgpt-", suffix=".tmp")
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
                "Upload to your Custom GPT's Knowledge panel."
            ),
            "export_path": str(path),
        }

    def test_connection(self) -> dict:
        return {
            "ok": True,
            "message": "ChatGPT adapter uses manual upload — no live connection.",
        }

    @classmethod
    def credentials_help(cls) -> str:
        return (
            "No credentials needed. After sync, upload the exported JSON file "
            "to your Custom GPT's Knowledge panel at platform.openai.com."
        )
