"""
extras/dashboard/csrf.py — Minimal in-memory CSRF token store with 1-hour TTL.

Tokens are issued per-session and validated via the X-Loadout-CSRF header.
Tokens are kept until TTL (not consumed on use) to support multiple browser tabs.
"""
from __future__ import annotations

import hmac
import secrets
import time
from threading import Lock

_TOKENS: dict[str, float] = {}  # token -> expiry epoch
_LOCK = Lock()
_TTL_SECONDS = 3600


def issue() -> str:
    """Issue and store a new CSRF token; return the token string."""
    token = secrets.token_urlsafe(32)
    with _LOCK:
        _TOKENS[token] = time.time() + _TTL_SECONDS
        _prune_locked()
    return token


def verify(token: str) -> bool:
    """Return True if *token* is known and not expired; False otherwise.

    Uses ``hmac.compare_digest`` for constant-time comparison to avoid
    leaking token existence via timing side-channels (W5 fix).  The full
    token set is always scanned (no early break on hit) so timing is
    uniform regardless of match position.
    """
    if not token:
        return False
    now = time.time()
    with _LOCK:
        valid = False
        for stored_token, expiry in list(_TOKENS.items()):
            if expiry < now:
                continue
            if hmac.compare_digest(stored_token, token):
                valid = True
                # Do NOT break — keep scanning to maintain constant-time behaviour.
        _prune_locked()
        return valid


def _prune_locked() -> None:
    """Remove all expired tokens. Must be called with _LOCK held."""
    now = time.time()
    for tok, exp in list(_TOKENS.items()):
        if exp < now:
            del _TOKENS[tok]
