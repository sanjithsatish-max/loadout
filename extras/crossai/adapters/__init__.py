"""
extras/crossai/adapters — Concrete adapter implementations.
"""

from extras.crossai.adapters.base import Adapter
from extras.crossai.adapters.chatgpt import ChatGPTAdapter
from extras.crossai.adapters.gemini import GeminiAdapter
from extras.crossai.adapters.codex import CodexAdapter
from extras.crossai.adapters.grok import GrokAdapter

__all__ = ["Adapter", "ChatGPTAdapter", "GeminiAdapter", "CodexAdapter", "GrokAdapter"]
