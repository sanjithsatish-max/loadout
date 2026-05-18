"""
extras/crossai/adapters/codex.py — OpenAI Codex context-prefix adapter.

Codex has no programmatic memory API in late 2026. The adapter exports a
markdown context blob the user pastes/uploads when starting a Codex session.
"""

from __future__ import annotations

import os
import tempfile
from datetime import datetime, timezone

from extras.crossai.adapters.base import Adapter
from extras.crossai.core import export_dir


class CodexAdapter(Adapter):
    target = "codex"

    def authenticate(self) -> bool:
        """No credentials needed — manual paste mode."""
        return True

    def push(self, nodes: list[dict]) -> dict:
        """Write a markdown context blob to exports/."""
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        path = export_dir() / f"codex-context-{ts}.md"

        lines: list[str] = [
            "# Loadout Memory Export — Codex Context",
            f"_Exported: {ts} UTC_",
            "",
            "Paste this block at the start of your Codex session so the assistant",
            "has access to your personal knowledge graph.",
            "",
            "## Memory nodes",
            "",
        ]
        for node in nodes:
            node_id = node.get("id", "unknown")
            node_type = node.get("type", "")
            node_domain = node.get("domain", "")
            summary = node.get("summary", "")
            header = f"### {node_id}"
            if node_type or node_domain:
                meta_parts = [p for p in (node_type, node_domain) if p]
                header += f" — {' / '.join(meta_parts)}"
            lines.append(header)
            lines.append("")
            lines.append(summary)
            lines.append("")

        content = "\n".join(lines)

        parent = path.parent
        parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=parent, prefix=".codex-", suffix=".tmp")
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
                "Paste contents at the start of your Codex session."
            ),
            "export_path": str(path),
        }

    def test_connection(self) -> dict:
        return {
            "ok": True,
            "message": "Codex adapter uses manual context paste — no live connection.",
        }

    @classmethod
    def credentials_help(cls) -> str:
        return (
            "No credentials needed. After sync, paste the exported markdown "
            "at the start of your Codex session."
        )
