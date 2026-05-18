"""
extras/crossai/core.py — SharePolicy dataclass, node-filter logic, sync_log.

All file I/O uses the atomic temp+os.replace pattern from installer/manifest.py.
No external dependencies — stdlib + PyYAML (already in requirements.txt).
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_CROSSAI_DIR = Path.home() / ".claude" / "loadout" / "crossai"


def export_dir() -> Path:
    """~/.claude/loadout/crossai/exports/ — creates if missing.

    Sets directory mode to 0o700 on POSIX so exports aren't traversable by
    other users (review #5 W2). No-op on Windows (chmod 0o700 doesn't carry
    POSIX semantics, but is safe — Windows ACLs already inherit user-only).
    """
    d = _CROSSAI_DIR / "exports"
    d.mkdir(parents=True, exist_ok=True)
    try:
        d.chmod(0o700)
    except OSError:
        # Some filesystems (FAT, certain network mounts) reject chmod;
        # don't fail export over a permissions hardening attempt.
        pass
    return d


def log_path() -> Path:
    """~/.claude/loadout/crossai/sync_log.jsonl"""
    _CROSSAI_DIR.mkdir(parents=True, exist_ok=True)
    return _CROSSAI_DIR / "sync_log.jsonl"


def _policy_path(target: str) -> Path:
    """~/.claude/loadout/crossai/share_policy.<target>.yaml"""
    _CROSSAI_DIR.mkdir(parents=True, exist_ok=True)
    return _CROSSAI_DIR / f"share_policy.{target}.yaml"


# ---------------------------------------------------------------------------
# SharePolicy
# ---------------------------------------------------------------------------

_VALID_TARGETS = frozenset({"chatgpt", "gemini", "codex", "grok"})


@dataclass
class SharePolicy:
    target: str
    domains: list[str] = field(default_factory=list)
    types: list[str] = field(default_factory=list)
    max_recency_days: int = 90
    exclude_tags: list[str] = field(default_factory=list)
    max_nodes_per_sync: int = 50

    def __post_init__(self) -> None:
        if self.target not in _VALID_TARGETS:
            raise ValueError(
                f"Invalid target: {self.target!r}. "
                f"Must be one of: {', '.join(sorted(_VALID_TARGETS))}"
            )
        if self.max_recency_days < 0:
            raise ValueError("max_recency_days must be >= 0 (0 = no recency limit)")
        if self.max_nodes_per_sync < 1:
            raise ValueError("max_nodes_per_sync must be >= 1")


# ---------------------------------------------------------------------------
# Node filter
# ---------------------------------------------------------------------------

def filter_nodes(policy: SharePolicy, all_nodes: list[dict]) -> list[dict]:
    """Pure function. Filters node summaries (NOT bodies) per policy.

    Applies domain, type, recency, and exclude_tags filters in order.
    Strips the 'body' key from any node that accidentally carries it.
    Returns a list capped at policy.max_nodes_per_sync.
    """
    now = datetime.now(timezone.utc)
    results: list[dict] = []

    for node in all_nodes:
        if len(results) >= policy.max_nodes_per_sync:
            break

        # Domain filter (empty list = all)
        if policy.domains:
            node_domain = node.get("domain") or ""
            if node_domain not in policy.domains:
                continue

        # Type filter (empty list = all)
        if policy.types:
            node_type = node.get("type") or ""
            if node_type not in policy.types:
                continue

        # Recency filter (0 = no limit)
        if policy.max_recency_days > 0:
            updated_raw = node.get("updated") or node.get("updated_at")
            if updated_raw is not None:
                try:
                    if isinstance(updated_raw, str):
                        # Parse ISO 8601 string
                        updated_dt = datetime.fromisoformat(
                            updated_raw.replace("Z", "+00:00")
                        )
                        if updated_dt.tzinfo is None:
                            updated_dt = updated_dt.replace(tzinfo=timezone.utc)
                    elif isinstance(updated_raw, datetime):
                        updated_dt = updated_raw
                        if updated_dt.tzinfo is None:
                            updated_dt = updated_dt.replace(tzinfo=timezone.utc)
                    else:
                        updated_dt = None  # type: ignore[assignment]

                    if updated_dt is not None:
                        # Use total_seconds()/86400 for whole-day semantics —
                        # timedelta.days uses floor division which leaks nodes
                        # up to 24h outside policy (review #5 blocker B2).
                        age_days = (now - updated_dt).total_seconds() / 86400
                        if age_days > policy.max_recency_days:
                            continue
                except (ValueError, TypeError):
                    # Unparseable date — let the node through rather than silently dropping it
                    pass

        # Exclude-tags filter
        if policy.exclude_tags:
            node_tags = node.get("tags") or []
            if isinstance(node_tags, str):
                node_tags = [t.strip() for t in node_tags.split(",")]
            if any(t in policy.exclude_tags for t in node_tags):
                continue

        # Strip body — v2 exports summaries only
        clean = {k: v for k, v in node.items() if k != "body"}
        results.append(clean)

    return results


# ---------------------------------------------------------------------------
# Sync log
# ---------------------------------------------------------------------------

def log_sync(
    target: str,
    count: int,
    success: bool,
    message: str = "",
) -> None:
    """Atomic-append a sync event to sync_log.jsonl.

    Uses the read-then-rewrite pattern with temp+os.replace so a crash
    mid-write cannot corrupt a previously good log file.
    """
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "target": target,
        "count": count,
        "success": success,
        "message": message,
    }
    line = json.dumps(entry, ensure_ascii=False) + "\n"

    dest = log_path()
    dest.parent.mkdir(parents=True, exist_ok=True)

    # Read existing content (may not exist yet)
    existing = b""
    if dest.exists():
        try:
            existing = dest.read_bytes()
        except OSError:
            existing = b""

    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=".sync_log-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(existing)
            fh.write(line.encode("utf-8"))
        os.replace(tmp, dest)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Policy persistence
# ---------------------------------------------------------------------------

def load_policy(target: str) -> SharePolicy:
    """Read ~/.claude/loadout/crossai/share_policy.<target>.yaml.
    Returns SharePolicy with defaults if file missing or malformed."""
    path = _policy_path(target)
    if not path.exists():
        return SharePolicy(target=target)

    try:
        import yaml  # PyYAML already in requirements.txt

        raw = path.read_text(encoding="utf-8")
        data = yaml.safe_load(raw) or {}
        if not isinstance(data, dict):
            return SharePolicy(target=target)

        return SharePolicy(
            target=data.get("target", target),
            domains=list(data.get("domains", [])),
            types=list(data.get("types", [])),
            max_recency_days=int(data.get("max_recency_days", 90)),
            exclude_tags=list(data.get("exclude_tags", [])),
            max_nodes_per_sync=int(data.get("max_nodes_per_sync", 50)),
        )
    except Exception as exc:  # noqa: BLE001
        print(
            f"[crossai] WARNING: could not load policy for {target}: {exc}",
            file=sys.stderr,
        )
        return SharePolicy(target=target)


def save_policy(policy: SharePolicy) -> None:
    """Atomic write to ~/.claude/loadout/crossai/share_policy.<target>.yaml."""
    import yaml  # PyYAML already in requirements.txt

    data = {
        "target": policy.target,
        "domains": policy.domains,
        "types": policy.types,
        "max_recency_days": policy.max_recency_days,
        "exclude_tags": policy.exclude_tags,
        "max_nodes_per_sync": policy.max_nodes_per_sync,
    }
    payload = yaml.dump(data, default_flow_style=False, allow_unicode=True)

    dest = _policy_path(policy.target)
    dest.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=".policy-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp, dest)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
