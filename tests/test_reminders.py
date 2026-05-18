"""
tests/test_reminders.py — Contract §9 test obligations for extras.proactive.reminders.
"""
import threading
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pytest

import extras.proactive.reminders as reminders_mod


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def isolated_queue(tmp_path, monkeypatch):
    """Redirect queue_path() to a temp file for every test."""
    q = tmp_path / "queue.jsonl"
    monkeypatch.setattr(reminders_mod, "queue_path", lambda: q)
    return q


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def utc(offset_seconds: float = 0) -> datetime:
    return datetime.now(timezone.utc) + timedelta(seconds=offset_seconds)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestEnqueue:
    def test_enqueue_returns_dict_with_expected_keys(self):
        r = reminders_mod.enqueue("test", "hello", utc(3600))
        assert r["kind"] == "test"
        assert r["message"] == "hello"
        assert r["fired"] is False
        assert "id" in r
        assert "scheduled_for" in r
        assert r["scheduled_for"].endswith("Z")

    def test_enqueue_creates_file(self, isolated_queue):
        reminders_mod.enqueue("test", "hello", utc(3600))
        assert isolated_queue.exists()

    def test_enqueue_multiple_entries(self, isolated_queue):
        reminders_mod.enqueue("a", "msg1", utc(3600))
        reminders_mod.enqueue("b", "msg2", utc(7200))
        lines = [l for l in isolated_queue.read_text().splitlines() if l.strip()]
        assert len(lines) == 2


class TestPending:
    def test_pending_returns_empty_when_queue_missing(self, isolated_queue):
        result = reminders_mod.pending(utc())
        assert result == []

    def test_pending_returns_empty_before_scheduled_time(self):
        """enqueue → pending(now) returns [] because scheduled is in the future."""
        reminders_mod.enqueue("test", "future", utc(3600))  # 1 hour from now
        result = reminders_mod.pending(utc())
        assert result == []

    def test_pending_returns_entry_after_scheduled_time(self):
        """enqueue → pending(time after scheduled) returns the entry."""
        reminders_mod.enqueue("test", "past reminder", utc(-1))  # 1 second ago
        result = reminders_mod.pending(utc())
        assert len(result) == 1
        assert result[0]["message"] == "past reminder"

    def test_pending_respects_fired_flag(self):
        """Fired entries must not appear in pending."""
        r = reminders_mod.enqueue("test", "already fired", utc(-1))
        reminders_mod.mark_fired(r["id"])
        result = reminders_mod.pending(utc())
        assert result == []

    def test_pending_mixed_entries(self):
        """Only past+unfired entries appear."""
        reminders_mod.enqueue("future", "not yet", utc(3600))
        r_past = reminders_mod.enqueue("past", "now", utc(-1))
        result = reminders_mod.pending(utc())
        assert len(result) == 1
        assert result[0]["id"] == r_past["id"]


class TestMarkFired:
    def test_mark_fired_flips_flag(self):
        r = reminders_mod.enqueue("test", "msg", utc(-1))
        reminders_mod.mark_fired(r["id"])
        result = reminders_mod.pending(utc())
        assert result == []

    def test_mark_fired_unknown_id_is_noop(self, isolated_queue):
        reminders_mod.enqueue("test", "msg", utc(-1))
        # Should not raise
        reminders_mod.mark_fired("nonexistent-id")
        result = reminders_mod.pending(utc())
        assert len(result) == 1

    def test_mark_fired_only_affects_matching_entry(self):
        r1 = reminders_mod.enqueue("a", "first", utc(-2))
        r2 = reminders_mod.enqueue("b", "second", utc(-1))
        reminders_mod.mark_fired(r1["id"])
        result = reminders_mod.pending(utc())
        assert len(result) == 1
        assert result[0]["id"] == r2["id"]


class TestConcurrentWrites:
    def test_concurrent_enqueues_produce_correct_count(self, isolated_queue):
        """5 threads each enqueue once — queue must have exactly 5 entries, all parseable."""
        import json

        errors = []

        def worker():
            try:
                reminders_mod.enqueue("concurrent", "msg", utc(3600))
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=worker) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert errors == [], f"Threads raised: {errors}"

        lines = [l for l in isolated_queue.read_text(encoding="utf-8").splitlines() if l.strip()]
        assert len(lines) == 5, f"Expected 5 lines, got {len(lines)}"
        for line in lines:
            parsed = json.loads(line)  # must not raise
            assert "id" in parsed
            assert parsed["fired"] is False
