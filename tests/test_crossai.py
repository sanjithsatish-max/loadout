"""tests/test_crossai.py — Tests for the v2 cross-AI memory adapters.

Covers CONTRACT.md §19 obligations. NO test makes real HTTP calls.
NO test touches the real ~/.claude/ or ~/superbrain/.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from extras.crossai import core
from extras.crossai.adapters import (
    ChatGPTAdapter,
    CodexAdapter,
    GeminiAdapter,
    GrokAdapter,
)


# ---------------------------------------------------------------------------
# SharePolicy
# ---------------------------------------------------------------------------

class TestSharePolicy:
    def test_defaults(self):
        p = core.SharePolicy(target="chatgpt")
        assert p.target == "chatgpt"
        assert p.domains == []
        assert p.types == []
        assert p.max_recency_days == 90
        assert p.exclude_tags == []
        assert p.max_nodes_per_sync == 50

    def test_rejects_invalid_target(self):
        with pytest.raises(ValueError, match="Invalid target"):
            core.SharePolicy(target="bogus")

    def test_rejects_negative_recency(self):
        with pytest.raises(ValueError, match="max_recency_days"):
            core.SharePolicy(target="chatgpt", max_recency_days=-1)

    def test_rejects_zero_max_nodes(self):
        with pytest.raises(ValueError, match="max_nodes_per_sync"):
            core.SharePolicy(target="chatgpt", max_nodes_per_sync=0)


# ---------------------------------------------------------------------------
# filter_nodes
# ---------------------------------------------------------------------------

def _now_iso():
    return datetime.now(timezone.utc).isoformat()


def _old_iso(days: int):
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


class TestFilterNodes:
    def test_empty_domains_matches_all(self):
        nodes = [
            {"id": "a", "domain": "cs", "summary": "x"},
            {"id": "b", "domain": "personal", "summary": "y"},
        ]
        out = core.filter_nodes(core.SharePolicy("chatgpt"), nodes)
        assert {n["id"] for n in out} == {"a", "b"}

    def test_specific_domains(self):
        nodes = [
            {"id": "a", "domain": "cs", "summary": "x"},
            {"id": "b", "domain": "personal", "summary": "y"},
        ]
        p = core.SharePolicy("chatgpt", domains=["cs"])
        out = core.filter_nodes(p, nodes)
        assert [n["id"] for n in out] == ["a"]

    def test_specific_types(self):
        nodes = [
            {"id": "a", "type": "concept", "summary": "x"},
            {"id": "b", "type": "decision", "summary": "y"},
        ]
        p = core.SharePolicy("chatgpt", types=["decision"])
        out = core.filter_nodes(p, nodes)
        assert [n["id"] for n in out] == ["b"]

    def test_recency_filter_excludes_old(self):
        nodes = [
            {"id": "fresh", "summary": "x", "updated": _now_iso()},
            {"id": "stale", "summary": "y", "updated": _old_iso(120)},
        ]
        p = core.SharePolicy("chatgpt", max_recency_days=30)
        out = core.filter_nodes(p, nodes)
        assert [n["id"] for n in out] == ["fresh"]

    def test_recency_boundary_precise_day(self):
        """Review #5 Blocker B2 regression — recency must use precise day calc.

        A node exactly 1 day + 1 second old should be EXCLUDED by
        max_recency_days=1 (timedelta.days would floor to 1 and let it pass).
        """
        boundary = (datetime.now(timezone.utc) - timedelta(days=1, seconds=1)).isoformat()
        nodes = [{"id": "borderline", "summary": "x", "updated": boundary}]
        p = core.SharePolicy("chatgpt", max_recency_days=1)
        out = core.filter_nodes(p, nodes)
        assert out == []

    def test_recency_zero_disables_limit(self):
        nodes = [
            {"id": "fresh", "summary": "x", "updated": _now_iso()},
            {"id": "ancient", "summary": "y", "updated": _old_iso(10000)},
        ]
        p = core.SharePolicy("chatgpt", max_recency_days=0)
        out = core.filter_nodes(p, nodes)
        assert len(out) == 2

    def test_exclude_tags(self):
        nodes = [
            {"id": "ok", "summary": "x", "tags": ["public"]},
            {"id": "vetoed", "summary": "y", "tags": ["secret"]},
        ]
        p = core.SharePolicy("chatgpt", exclude_tags=["secret"])
        out = core.filter_nodes(p, nodes)
        assert [n["id"] for n in out] == ["ok"]

    def test_max_nodes_cap(self):
        nodes = [{"id": f"n{i}", "summary": "x"} for i in range(100)]
        p = core.SharePolicy("chatgpt", max_nodes_per_sync=10)
        out = core.filter_nodes(p, nodes)
        assert len(out) == 10

    def test_strips_body(self):
        nodes = [{"id": "a", "summary": "x", "body": "should not leak"}]
        out = core.filter_nodes(core.SharePolicy("chatgpt"), nodes)
        assert "body" not in out[0]


# ---------------------------------------------------------------------------
# log_sync
# ---------------------------------------------------------------------------

class TestLogSync:
    def test_append_valid_jsonl(self, tmp_path, monkeypatch):
        monkeypatch.setattr(core, "_CROSSAI_DIR", tmp_path)
        core.log_sync("chatgpt", 5, success=True, message="ok")
        core.log_sync("gemini", 0, success=False, message="auth missing")
        lines = (tmp_path / "sync_log.jsonl").read_text().splitlines()
        assert len(lines) == 2
        e1 = json.loads(lines[0])
        e2 = json.loads(lines[1])
        assert e1["target"] == "chatgpt"
        assert e1["count"] == 5
        assert e1["success"] is True
        assert e2["target"] == "gemini"
        assert e2["success"] is False


# ---------------------------------------------------------------------------
# Adapters — push() writes export with predictable name
# ---------------------------------------------------------------------------

class TestAdapterPush:
    def test_atomic_write_behavior(self, tmp_path, monkeypatch):
        """Atomic write semantics are shared via _write_export — test once on ChatGPT.

        Verifies the file is written, the return shape is correct, and that the
        export file lands at the expected path. Body-stripping is filter_nodes'
        responsibility; adapters receive already-filtered nodes.
        """
        monkeypatch.setattr(core, "_CROSSAI_DIR", tmp_path)
        nodes = [
            {"id": "a", "type": "concept", "domain": "cs", "summary": "alpha"},
            {"id": "b", "type": "decision", "domain": "cs", "summary": "beta"},
        ]
        adapter = ChatGPTAdapter()
        result = adapter.push(nodes)
        assert result["accepted"] == 2
        assert result["rejected"] == 0
        assert result["export_path"] is not None
        path = Path(result["export_path"])
        assert path.exists()
        assert path.name.startswith("chatgpt-")
        assert path.name.endswith(".json")
        # Verify it's valid JSON
        import json as _json
        data = _json.loads(path.read_text())
        assert data["format"] == "loadout-crossai-v1"
        assert len(data["nodes"]) == 2

    @pytest.mark.parametrize(
        "adapter_cls,prefix,suffix",
        [
            (ChatGPTAdapter, "chatgpt-", ".json"),
            (GeminiAdapter, "gemini-system-instruction-", ".txt"),
            (CodexAdapter, "codex-context-", ".md"),
            (GrokAdapter, "grok-memories-", ".md"),
        ],
    )
    def test_filename_pattern(self, tmp_path, monkeypatch, adapter_cls, prefix, suffix):
        """All adapters produce a correctly-named export file."""
        monkeypatch.setattr(core, "_CROSSAI_DIR", tmp_path)
        nodes = [{"id": "a", "summary": "x"}]
        result = adapter_cls().push(nodes)
        path = Path(result["export_path"])
        assert path.name.startswith(prefix)
        assert path.name.endswith(suffix)


# ---------------------------------------------------------------------------
# Adapters — test_connection
# ---------------------------------------------------------------------------

class TestAdapterConnection:
    def test_chatgpt_static(self):
        result = ChatGPTAdapter().test_connection()
        assert result["ok"] is True

    def test_codex_static(self):
        result = CodexAdapter().test_connection()
        assert result["ok"] is True

    def test_grok_static(self):
        result = GrokAdapter().test_connection()
        assert result["ok"] is True

    def test_gemini_without_key(self, monkeypatch):
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        result = GeminiAdapter().test_connection()
        assert result["ok"] is True
        assert "GEMINI_API_KEY" in result["message"]

    def test_gemini_with_key_mocked(self, monkeypatch):
        monkeypatch.setenv("GEMINI_API_KEY", "fake-key")
        fake_response = type("R", (), {"status": 200})()
        ctx = type("C", (), {
            "__enter__": lambda self: fake_response,
            "__exit__": lambda self, *args: None,
        })()
        with patch("urllib.request.urlopen", return_value=ctx):
            result = GeminiAdapter().test_connection()
        assert result["ok"] is True


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

class TestCLI:
    def test_list_targets(self, capsys):
        from extras.crossai.cli import main
        rc = main(["list-targets"])
        out = capsys.readouterr().out
        assert rc == 0
        assert "chatgpt" in out
        assert "gemini" in out
        assert "codex" in out
        assert "grok" in out

    def test_invalid_target_exits_nonzero(self):
        from extras.crossai.cli import main
        with pytest.raises(SystemExit) as exc:
            main(["sync", "--target", "bogus"])
        assert exc.value.code != 0

    def test_dry_run_does_not_write(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(core, "_CROSSAI_DIR", tmp_path)
        with patch(
            "extras.crossai.cli._list_superbrain_nodes",
            return_value=[{"id": "a", "summary": "x"}],
        ):
            from extras.crossai.cli import main
            rc = main(["sync", "--target", "chatgpt", "--dry-run"])
        out = capsys.readouterr().out
        assert rc == 0
        assert "DRY RUN" in out
        assert not (tmp_path / "exports").exists() or not any(
            (tmp_path / "exports").iterdir()
        )

    def test_show_policy(self, tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(core, "_CROSSAI_DIR", tmp_path)
        from extras.crossai.cli import main
        rc = main(["show-policy", "--target", "gemini"])
        out = capsys.readouterr().out
        assert rc == 0
        assert "gemini" in out
        assert "max_recency_days" in out


# ---------------------------------------------------------------------------
# Policy round-trip
# ---------------------------------------------------------------------------

class TestPolicyPersistence:
    def test_round_trip(self, tmp_path, monkeypatch):
        monkeypatch.setattr(core, "_CROSSAI_DIR", tmp_path)
        p = core.SharePolicy(
            target="codex",
            domains=["cs"],
            types=["decision"],
            max_recency_days=30,
            exclude_tags=["draft"],
            max_nodes_per_sync=25,
        )
        core.save_policy(p)
        loaded = core.load_policy("codex")
        assert loaded.target == "codex"
        assert loaded.domains == ["cs"]
        assert loaded.types == ["decision"]
        assert loaded.max_recency_days == 30
        assert loaded.exclude_tags == ["draft"]
        assert loaded.max_nodes_per_sync == 25

    def test_load_defaults_when_missing(self, tmp_path, monkeypatch):
        monkeypatch.setattr(core, "_CROSSAI_DIR", tmp_path)
        loaded = core.load_policy("grok")
        assert loaded.target == "grok"
        assert loaded.max_recency_days == 90
