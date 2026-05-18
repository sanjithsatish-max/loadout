"""
extras/webhooks/adapters — Platform bridge implementations.
"""
from .telegram import TelegramBridge
from .discord import DiscordBridge
from .sms import SMSBridge

__all__ = ["TelegramBridge", "DiscordBridge", "SMSBridge"]
