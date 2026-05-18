"""
extras/crossai — Cross-AI memory adapters for Loadout v2.

Bridges Superbrain nodes into ChatGPT, Gemini, Codex, and Grok so the
user's memory follows them across AI assistants.
"""

from __future__ import annotations

from extras.crossai import core
from extras.crossai.adapters import chatgpt, codex, gemini, grok

__all__ = ["core", "chatgpt", "codex", "gemini", "grok"]
