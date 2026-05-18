"""
tests/test_dashboard.py — Tests for extras/dashboard (W3 scope).

Uses FastAPI's TestClient. Never touches the real ~/superbrain/ or ~/.claude/.
All file I/O is redirected via monkeypatching.

Ordering note: tail_jsonl returns entries in file order (oldest first);
api_classifications / api_invocations return them NEWEST FIRST (reversed).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_app():
    """Import and build the FastAPI app fresh for each test."""
    from extras.dashboard.app import create_app

    return create_app()


# ---------------------------------------------------------------------------
# 1. /healthz
# ---------------------------------------------------------------------------


def test_healthz():
    from fastapi.testclient import TestClient

    client = TestClient(_make_app())
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


# ---------------------------------------------------------------------------
# 2. /api/manifest — returns {"installed": false} when manifest absent
# ---------------------------------------------------------------------------


def test_manifest_not_installed(tmp_path, monkeypatch):
    """When manifest file does not exist, return {"installed": false}."""
    missing = tmp_path / "nonexistent" / "manifest.json"

    import installer.manifest as m_mod

    monkeypatch.setattr(m_mod, "manifest_path", lambda: missing)

    from fastapi.testclient import TestClient

    client = TestClient(_make_app())
    resp = client.get("/api/manifest")
    assert resp.status_code == 200
    assert resp.json() == {"installed": False}


# ---------------------------------------------------------------------------
# 3. /api/manifest — returns parsed manifest when present
# ---------------------------------------------------------------------------


def test_manifest_present(tmp_path, monkeypatch):
    """When manifest exists, return the parsed dict."""
    manifest_data = {
        "loadout_version": "1.0.0",
        "platform": "windows",
        "bundles": [],
        "components": [],
    }
    manifest_file = tmp_path / "manifest.json"
    manifest_file.write_text(json.dumps(manifest_data), encoding="utf-8")

    import installer.manifest as m_mod

    monkeypatch.setattr(m_mod, "manifest_path", lambda: manifest_file)

    from fastapi.testclient import TestClient

    client = TestClient(_make_app())
    resp = client.get("/api/manifest")
    assert resp.status_code == 200
    data = resp.json()
    assert data["loadout_version"] == "1.0.0"
    assert data["platform"] == "windows"


# ---------------------------------------------------------------------------
# 4. /api/classifications — returns [] when log missing (no 500)
# ---------------------------------------------------------------------------


def test_classifications_missing_log(tmp_path, monkeypatch):
    """Missing log file must return [] with HTTP 200, not 500."""
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))

    from fastapi.testclient import TestClient

    client = TestClient(_make_app())
    resp = client.get("/api/classifications")
    assert resp.status_code == 200
    assert resp.json() == []


# ---------------------------------------------------------------------------
# 5. /api/classifications — returns last 5 entries when 10 written (newest first)
# ---------------------------------------------------------------------------


def test_classifications_tail(tmp_path, monkeypatch):
    """tail_jsonl returns the last N entries; endpoint returns newest first."""
    log_dir = (
        tmp_path / ".claude" / "skills" / "auto-invoke" / "log"
    )
    log_dir.mkdir(parents=True)
    log_file = log_dir / "classifications.jsonl"

    entries = [{"seq": i, "prompt": f"prompt {i}"} for i in range(10)]
    log_file.write_text(
        "\n".join(json.dumps(e) for e in entries) + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))

    from fastapi.testclient import TestClient

    client = TestClient(_make_app())
    resp = client.get("/api/classifications?limit=5")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 5
    # Newest first: seq 9 should be first, 5 last
    assert data[0]["seq"] == 9
    assert data[-1]["seq"] == 5


# ---------------------------------------------------------------------------
# 6. /api/superbrain/nodes — rejects directory traversal
# ---------------------------------------------------------------------------


def test_superbrain_traversal_rejected(tmp_path, monkeypatch):
    """domain=../etc must return [] not 500 and must not traverse paths."""
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))

    from fastapi.testclient import TestClient

    client = TestClient(_make_app())
    resp = client.get("/api/superbrain/nodes?domain=../etc")
    assert resp.status_code == 200
    assert resp.json() == []


# ---------------------------------------------------------------------------
# 7. /api/superbrain/nodes — happy path with 3 fake nodes
# ---------------------------------------------------------------------------


def test_superbrain_nodes_happy_path(tmp_path, monkeypatch):
    """Three nodes in a tmp superbrain dir are returned correctly."""
    sb_dir = tmp_path / "superbrain"
    sb_dir.mkdir()

    nodes = [
        {
            "id": "node-alpha",
            "type": "concept",
            "domain": "ml",
            "summary": "Alpha summary",
        },
        {
            "id": "node-beta",
            "type": "project",
            "domain": "design",
            "summary": "Beta summary",
        },
        {
            "id": "node-gamma",
            "type": "concept",
            "domain": "ml",
            "summary": "Gamma summary",
        },
    ]

    for n in nodes:
        fm = (
            "---\n"
            f"id: {n['id']}\n"
            f"type: {n['type']}\n"
            f"domain: {n['domain']}\n"
            f"summary: {n['summary']}\n"
            "---\n"
            "Body content that must NOT appear in results.\n"
        )
        (sb_dir / f"{n['id']}.md").write_text(fm, encoding="utf-8")

    # Monkeypatch list_superbrain's _base via its keyword arg by patching readers
    import extras.dashboard.readers as readers_mod

    original_list = readers_mod.list_superbrain

    def patched_list(domain=None, type_=None, limit=50, **kwargs):
        return original_list(domain=domain, type_=type_, limit=limit, _base=sb_dir)

    monkeypatch.setattr(readers_mod, "list_superbrain", patched_list)

    from fastapi.testclient import TestClient

    client = TestClient(_make_app())
    resp = client.get("/api/superbrain/nodes")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 3

    ids = {n["id"] for n in data}
    assert "node-alpha" in ids
    assert "node-beta" in ids
    assert "node-gamma" in ids

    # Verify body content is not present
    for node in data:
        assert "Body content" not in str(node)


# ---------------------------------------------------------------------------
# 8. Module importable without FastAPI installed (import-only smoke test)
# ---------------------------------------------------------------------------


def test_package_importable_without_calling_create_app():
    """extras.dashboard must be importable; create_app only needs FastAPI when called."""
    import importlib

    mod = importlib.import_module("extras.dashboard")
    assert hasattr(mod, "create_app")
    # If we get here without ImportError, the obligation is met.


# ---------------------------------------------------------------------------
# 9. list_superbrain _is_safe_filter guard — no monkeypatch, direct call
# ---------------------------------------------------------------------------


def test_list_superbrain_traversal_guard_direct(tmp_path):
    """list_superbrain with traversal domain returns [] without monkeypatching.

    This test calls the function directly with _base=tmp_path so the guard
    is exercised without relying on the monkeypatched Path.home().
    If anyone removes _is_safe_filter, this test catches it.
    """
    from extras.dashboard.readers import list_superbrain

    result = list_superbrain(domain="..", _base=tmp_path)
    assert result == [], f"Expected [] for traversal domain, got {result!r}"

    result2 = list_superbrain(domain="../etc", _base=tmp_path)
    assert result2 == [], f"Expected [] for '../etc' domain, got {result2!r}"

    result3 = list_superbrain(type_="../../secret", _base=tmp_path)
    assert result3 == [], f"Expected [] for traversal type_, got {result3!r}"
