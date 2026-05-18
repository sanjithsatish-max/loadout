"""
extras/dashboard/readers.py — Pure read-only helpers for the dashboard.

No FastAPI imports. All functions return plain Python objects.
Missing files return empty results; they never raise to callers.
"""

from __future__ import annotations

import collections
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Voice helpers (v1.5)
# ---------------------------------------------------------------------------

_VOICE_DIR = Path.home() / ".claude" / "loadout" / "voice"
_VOICE_LAST_RESP = _VOICE_DIR / "last_response.txt"
_VOICE_MODEL = _VOICE_DIR / "models" / "ggml-tiny.en.bin"
_MAX_VOICE_BYTES = 64 * 1024  # 64 KB


def read_voice_last_response() -> str:
    """
    Return the contents of ~/.claude/loadout/voice/last_response.txt.

    Returns "" if the file is missing or unreadable. Truncates at 64 KB.
    """
    path = Path.home() / ".claude" / "loadout" / "voice" / "last_response.txt"
    try:
        if not path.exists():
            return ""
        raw = path.read_bytes()
        if len(raw) > _MAX_VOICE_BYTES:
            raw = raw[:_MAX_VOICE_BYTES]
        return raw.decode("utf-8", errors="replace")
    except OSError as exc:
        print(f"[dashboard] WARNING: could not read voice last_response: {exc}", file=sys.stderr)
        return ""


def voice_status() -> dict:
    """
    Return a dict with keys: listening (bool | None), model_present (bool), last_wake (str | None).

    listening:
        True  — wake_listener process detected via psutil.
        False — psutil available, no matching process found.
        None  — psutil not installed; status unknown.
    model_present:
        True if ~/.claude/loadout/voice/models/ggml-tiny.en.bin exists.
    last_wake:
        ISO 8601 UTC mtime of last_response.txt, or None if file absent.
    """
    model_path = Path.home() / ".claude" / "loadout" / "voice" / "models" / "ggml-tiny.en.bin"
    last_resp = Path.home() / ".claude" / "loadout" / "voice" / "last_response.txt"

    last_wake: str | None = None
    if last_resp.exists():
        try:
            mtime = last_resp.stat().st_mtime
            last_wake = datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat()
        except OSError:
            pass

    listening: bool | None = False
    try:
        import psutil  # optional dependency

        for p in psutil.process_iter(["cmdline"]):
            try:
                cmd = p.info["cmdline"] or []
                if any("wake_listener" in str(c) for c in cmd):
                    listening = True
                    break
            except Exception:  # noqa: BLE001
                continue
    except ImportError:
        listening = None

    return {
        "listening": listening,
        "model_present": model_path.exists(),
        "last_wake": last_wake,
    }


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------


def read_manifest() -> dict | None:
    """
    Load the Loadout manifest via installer.manifest.load().

    Returns the manifest dict, or None if not installed.
    Single source of truth: installer.manifest owns the schema and path.
    """
    try:
        from installer import manifest as _m
        return _m.load()
    except Exception as exc:  # noqa: BLE001
        print(f"[dashboard] WARNING: could not load manifest: {exc}", file=sys.stderr)
        return None


# ---------------------------------------------------------------------------
# JSONL tail
# ---------------------------------------------------------------------------


def tail_jsonl(path: Path, limit: int = 50) -> list[dict]:
    """
    Return the LAST *limit* valid JSON lines from a JSONL file.

    Uses collections.deque(maxlen=limit) so only *limit* lines are held in
    memory regardless of file size — safe for multi-GB logs.

    Missing file → [].
    Malformed lines → skipped with a stderr warning; never raises.
    Ordering: newest last (file order); callers may reverse as needed.
    """
    if not path.exists():
        return []

    raw_lines: collections.deque[str] = collections.deque(maxlen=limit)
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    raw_lines.append(line)
    except OSError as exc:
        print(f"[dashboard] WARNING: could not read {path}: {exc}", file=sys.stderr)
        return []

    results: list[dict] = []
    for line in raw_lines:
        try:
            results.append(json.loads(line))
        except json.JSONDecodeError as exc:
            print(
                f"[dashboard] WARNING: skipping malformed JSONL line in {path}: {exc}",
                file=sys.stderr,
            )
    return results


# ---------------------------------------------------------------------------
# Superbrain node listing
# ---------------------------------------------------------------------------

_UNSAFE_CHARS = frozenset({"..", "/", "\\"})


def _is_safe_filter(value: str) -> bool:
    """Return False if *value* contains path-traversal sequences."""
    if ".." in value or "/" in value or "\\" in value:
        return False
    return True


def list_superbrain(
    domain: str | None = None,
    type_: str | None = None,
    limit: int = 50,
    *,
    _base: Path | None = None,
) -> list[dict]:
    """
    Walk ~/superbrain/ and return node summaries parsed from YAML frontmatter.

    Parameters
    ----------
    domain:
        Optional filter on the ``domain`` frontmatter key.
    type_:
        Optional filter on the ``type`` frontmatter key.
    limit:
        Maximum number of results.
    _base:
        Override the superbrain root (used by tests).

    Returns
    -------
    list of dicts with keys: id, type, domain, summary, path.
    NEVER includes body content — frontmatter only.

    Security: if *domain* or *type_* contain ``..``, ``/``, or ``\\``
    the function returns [] immediately (no traversal possible).
    """
    # Input validation — reject traversal-looking values
    if domain is not None and not _is_safe_filter(domain):
        return []
    if type_ is not None and not _is_safe_filter(type_):
        return []

    base = _base if _base is not None else Path.home() / "superbrain"
    if not base.exists():
        return []

    results: list[dict] = []
    for md_path in base.rglob("*.md"):
        if len(results) >= limit:
            break
        fm = _parse_frontmatter(md_path)
        if fm is None:
            continue
        # Apply filters
        if domain is not None and fm.get("domain") != domain:
            continue
        if type_ is not None and fm.get("type") != type_:
            continue
        results.append(
            {
                "id": fm.get("id", md_path.stem),
                "type": fm.get("type"),
                "domain": fm.get("domain"),
                "summary": fm.get("summary"),
                "path": str(md_path),
            }
        )
    return results


def _parse_frontmatter(path: Path) -> dict | None:
    """
    Parse YAML frontmatter (between ``---`` delimiters) from a Markdown file.

    Returns the parsed dict or None if no frontmatter found or on error.
    Body content is intentionally discarded.
    """
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None

    if not text.startswith("---"):
        return None

    end = text.find("\n---", 3)
    if end == -1:
        return None

    yaml_block = text[3:end].strip()
    try:
        import yaml  # pyyaml is already in requirements.txt
        data = yaml.safe_load(yaml_block)
        if isinstance(data, dict):
            return data
    except Exception as exc:  # noqa: BLE001
        print(f"[dashboard] WARNING: bad frontmatter in {path}: {exc}", file=sys.stderr)
    return None
