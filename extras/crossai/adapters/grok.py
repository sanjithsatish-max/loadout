"""
extras/crossai/adapters/grok.py — xAI Grok memories-preface adapter.

Grok has a "Memories" UI but no programmatic write API as of late 2026.
The adapter formats nodes as a "Remember these about me:" preface the user
pastes into a Grok conversation to seed Memories.
"""

from __future__ import annotations

import os
import tempfile
from datetime import datetime, timezone

from extras.crossai.adapters.base import Adapter
from extras.crossai.core import export_dir


class GrokAdapter(Adapter):
    target = "grok"

    def authenticate(self) -> bool:
        """No credentials needed — manual paste mode in v2."""
        return True

    def push(self, nodes: list[dict]) -> dict:
        """Write a 'Remember these about me' preface to exports/."""
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        path = export_dir() / f"grok-memories-{ts}.md"

        lines: list[str] = [
            "Remember these about me (paste into a Grok conversation to seed Memories):",
            "",
        ]
        for node in nodes:
            node_id = node.get("id", "unknown")
            node_type = node.get("type", "")
            node_domain = node.get("domain", "")
            summary = node.get("summary", "")
            meta_parts = [p for p in (node_type, node_domain) if p]
            meta = f" [{' / '.join(meta_parts)}]" if meta_parts else ""
            lines.append(f"- {node_id}{meta}: {summary}")

        lines.append("")
        lines.append("Save these as Memories so you have context for future conversations.")
        content = "\n".join(lines)

        parent = path.parent
        parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=parent, prefix=".grok-", suffix=".tmp")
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
                "Paste into a Grok conversation to seed Memories."
            ),
            "export_path": str(path),
        }

    def test_connection(self) -> dict:
        return {
            "ok": True,
            "message": "Grok adapter uses manual paste — no live connection in v2.",
        }

    @classmethod
    def credentials_help(cls) -> str:
        return (
            "No credentials needed. After sync, paste the exported markdown "
            "into a Grok conversation to seed Memories. "
            "XAI_API_KEY is reserved for future direct-API integration."
        )
