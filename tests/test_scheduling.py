"""
tests/test_scheduling.py — Contract §16 tests for extras.scheduling.

ALL OS scheduler calls are mocked — no real schtasks/launchctl/systemctl.
"""

from __future__ import annotations

import json
import sys
import types
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch, call

import pytest

# ---------------------------------------------------------------------------
# Module imports
# ---------------------------------------------------------------------------
import extras.scheduling.scheduler as sched
import extras.scheduling.platform_windows as plat_win
import extras.scheduling.platform_macos as plat_mac
import extras.scheduling.platform_linux as plat_lin


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def isolated_registry(tmp_path, monkeypatch):
    """Redirect registry to a temp path for every test."""
    registry_file = tmp_path / "scheduled_tasks.json"
    monkeypatch.setattr(sched, "_registry_path", lambda: registry_file)
    return registry_file


@pytest.fixture()
def mock_win_subprocess(monkeypatch):
    """Mock subprocess.run in platform_windows."""
    mock = MagicMock(return_value=MagicMock(stdout="", stderr="", returncode=0))
    monkeypatch.setattr(plat_win.subprocess, "run", mock)
    return mock


@pytest.fixture()
def mock_mac_subprocess(monkeypatch):
    """Mock subprocess.run in platform_macos."""
    mock = MagicMock(return_value=MagicMock(stdout="", stderr="", returncode=0))
    monkeypatch.setattr(plat_mac.subprocess, "run", mock)
    return mock


@pytest.fixture()
def mock_lin_subprocess(monkeypatch):
    """Mock subprocess.run in platform_linux."""
    mock = MagicMock(return_value=MagicMock(stdout="", stderr="", returncode=0))
    monkeypatch.setattr(plat_lin.subprocess, "run", mock)
    return mock


# ---------------------------------------------------------------------------
# 1. validate_cron
# ---------------------------------------------------------------------------

class TestValidateCron:
    def test_valid_five_field(self):
        result = sched.validate_cron("0 9 * * *")
        assert result == ("0", "9", "*", "*", "*")

    def test_valid_all_wildcards(self):
        result = sched.validate_cron("* * * * *")
        assert result == ("*", "*", "*", "*", "*")

    def test_valid_step(self):
        result = sched.validate_cron("*/15 * * * *")
        assert result == ("*/15", "*", "*", "*", "*")

    def test_four_fields_raises(self):
        with pytest.raises(ValueError, match="5 fields"):
            sched.validate_cron("0 9 * *")

    def test_six_fields_raises(self):
        with pytest.raises(ValueError, match="5 fields"):
            sched.validate_cron("0 9 * * * *")

    def test_list_raises(self):
        with pytest.raises(ValueError, match="Lists"):
            sched.validate_cron("0,30 9 * * *")

    def test_range_raises(self):
        with pytest.raises(ValueError, match="Ranges"):
            sched.validate_cron("0 9-17 * * *")

    def test_out_of_range_minute_raises(self):
        with pytest.raises(ValueError, match="out of range"):
            sched.validate_cron("60 9 * * *")

    def test_out_of_range_hour_raises(self):
        with pytest.raises(ValueError, match="out of range"):
            sched.validate_cron("0 25 * * *")


# ---------------------------------------------------------------------------
# 2. scheduler.add
# ---------------------------------------------------------------------------

class TestSchedulerAdd:
    def test_add_calls_platform_register_and_returns_id(self, monkeypatch):
        mock_mod = MagicMock()
        monkeypatch.setattr(sched, "_get_platform_module", lambda p=None: (mock_mod, "windows"))

        task_id = sched.add("daily review", "0 9 * * *", "Review your tasks.")
        assert task_id  # non-empty UUID
        mock_mod.register.assert_called_once()
        call_args = mock_mod.register.call_args[0]
        assert call_args[0] == task_id
        assert call_args[1] == "0 9 * * *"
        assert call_args[2] == "daily review"

    def test_add_persists_to_registry(self, monkeypatch):
        mock_mod = MagicMock()
        monkeypatch.setattr(sched, "_get_platform_module", lambda p=None: (mock_mod, "windows"))

        task_id = sched.add("test task", "0 9 * * *", "Hello.")
        data = sched._registry_load()
        assert len(data["tasks"]) == 1
        assert data["tasks"][0]["id"] == task_id
        assert data["tasks"][0]["name"] == "test task"
        assert data["tasks"][0]["message"] == "Hello."

    def test_add_invalid_cron_raises(self, monkeypatch):
        mock_mod = MagicMock()
        monkeypatch.setattr(sched, "_get_platform_module", lambda p=None: (mock_mod, "windows"))

        with pytest.raises(ValueError):
            sched.add("bad task", "0 9 * *", "msg")
        mock_mod.register.assert_not_called()


# ---------------------------------------------------------------------------
# 3. scheduler.remove
# ---------------------------------------------------------------------------

class TestSchedulerRemove:
    def test_remove_calls_platform_unregister_and_cleans_registry(self, monkeypatch):
        mock_mod = MagicMock()
        monkeypatch.setattr(sched, "_get_platform_module", lambda p=None: (mock_mod, "windows"))

        task_id = sched.add("my task", "0 9 * * *", "msg")
        assert len(sched._registry_load()["tasks"]) == 1

        sched.remove(task_id)
        mock_mod.unregister.assert_called_once_with(task_id)
        assert sched._registry_load()["tasks"] == []

    def test_remove_nonexistent_is_idempotent(self, monkeypatch):
        mock_mod = MagicMock()
        monkeypatch.setattr(sched, "_get_platform_module", lambda p=None: (mock_mod, "windows"))
        # Should not raise
        sched.remove("nonexistent-id")
        mock_mod.unregister.assert_not_called()


# ---------------------------------------------------------------------------
# 4. scheduler.list_scheduled
# ---------------------------------------------------------------------------

class TestListScheduled:
    def test_list_empty_when_no_tasks(self):
        result = sched.list_scheduled()
        assert result == []

    def test_list_returns_tasks_with_next_fire(self, monkeypatch):
        mock_mod = MagicMock()
        monkeypatch.setattr(sched, "_get_platform_module", lambda p=None: (mock_mod, "windows"))

        sched.add("morning", "0 9 * * *", "Good morning!")
        result = sched.list_scheduled()
        assert len(result) == 1
        r = result[0]
        assert r["name"] == "morning"
        assert r["cron"] == "0 9 * * *"
        assert r["message"] == "Good morning!"
        assert r["next_fire"] is not None  # croniter computed a value
        assert "T" in r["next_fire"]


# ---------------------------------------------------------------------------
# 5. scheduler.fire_handler
# ---------------------------------------------------------------------------

class TestFireHandler:
    def test_fire_handler_enqueues_into_v1_reminders(self, tmp_path, monkeypatch):
        """fire_handler should call _v1_reminders.enqueue with correct args."""
        # Seed a task in the registry
        task = {
            "id": "test-task-id",
            "name": "morning review",
            "cron": "0 9 * * *",
            "message": "Time for your daily review.",
            "platform": "windows",
            "created_at": "2026-05-17T09:00:00Z",
        }
        data = {"tasks": [task]}
        sched._registry_save(data)

        # Mock the v1 reminders module
        mock_reminders = MagicMock()
        fake_extras_proactive = types.ModuleType("extras.proactive")
        fake_extras_proactive.reminders = mock_reminders

        with patch.dict("sys.modules", {
            "extras.proactive": fake_extras_proactive,
            "extras.proactive.reminders": mock_reminders,
        }):
            sched.fire_handler("test-task-id")

        mock_reminders.enqueue.assert_called_once()
        call_kwargs = mock_reminders.enqueue.call_args
        # kind should contain the task name
        assert "morning review" in str(call_kwargs)
        # message should match
        assert "Time for your daily review." in str(call_kwargs)

    def test_fire_handler_noop_for_unknown_task(self, monkeypatch):
        """fire_handler with unknown task_id must not raise."""
        mock_reminders = MagicMock()
        fake_module = types.ModuleType("extras.proactive")
        fake_module.reminders = mock_reminders
        with patch.dict("sys.modules", {
            "extras.proactive": fake_module,
            "extras.proactive.reminders": mock_reminders,
        }):
            sched.fire_handler("nonexistent-uuid")
        mock_reminders.enqueue.assert_not_called()


# ---------------------------------------------------------------------------
# 6. Platform: Windows
# ---------------------------------------------------------------------------

class TestPlatformWindows:
    def test_register_calls_schtasks_create(self, mock_win_subprocess):
        plat_win.register("abc-123", "0 9 * * *", "my task")
        mock_win_subprocess.assert_called_once()
        cmd = mock_win_subprocess.call_args[0][0]
        assert "schtasks" in cmd
        assert "/Create" in cmd
        assert "loadout-abc-123" in cmd

    def test_unregister_calls_schtasks_delete(self, mock_win_subprocess):
        plat_win.unregister("abc-123")
        mock_win_subprocess.assert_called_once()
        cmd = mock_win_subprocess.call_args[0][0]
        assert "/Delete" in cmd
        assert "loadout-abc-123" in cmd

    def test_list_tasks_returns_loadout_tasks(self, mock_win_subprocess):
        csv_output = (
            '"TaskName","Next Run Time","Status"\r\n'
            '"\\loadout-abc-123","5/18/2026 9:00:00 AM","Ready"\r\n'
            '"\\other-task","5/18/2026 10:00:00 AM","Ready"\r\n'
        )
        mock_win_subprocess.return_value = MagicMock(stdout=csv_output, stderr="", returncode=0)
        tasks = plat_win.list_tasks()
        ids = [t["id"] for t in tasks]
        assert "abc-123" in ids
        # Should NOT include "other-task" (no loadout- prefix)
        assert not any("other-task" in t["id"] for t in tasks)

    def test_cron_to_schtasks_daily(self):
        sc, mod, st = plat_win._cron_to_schtasks("0 9 * * *")
        assert sc == "DAILY"
        assert st == "09:00"

    def test_cron_to_schtasks_weekly(self):
        sc, mod, st = plat_win._cron_to_schtasks("0 9 * * 1")
        assert sc == "WEEKLY"
        assert "MON" in mod
        assert st == "09:00"

    def test_cron_to_schtasks_minute_step(self):
        sc, mod, st = plat_win._cron_to_schtasks("*/15 * * * *")
        assert sc == "MINUTE"
        assert "15" in mod


# ---------------------------------------------------------------------------
# 7. Platform: macOS
# ---------------------------------------------------------------------------

class TestPlatformMacos:
    def test_register_writes_plist_and_calls_launchctl(self, tmp_path, monkeypatch, mock_mac_subprocess):
        agents_dir = tmp_path / "LaunchAgents"
        agents_dir.mkdir(parents=True)
        monkeypatch.setattr(plat_mac, "_plist_path",
                            lambda tid: agents_dir / f"com.loadout.{tid}.plist")

        plat_mac.register("mac-123", "0 9 * * *", "my task")
        plist = agents_dir / "com.loadout.mac-123.plist"
        assert plist.exists()
        content = plist.read_text()
        assert "mac-123" in content
        assert "launchctl" in str(mock_mac_subprocess.call_args)

    def test_unregister_removes_plist(self, tmp_path, monkeypatch, mock_mac_subprocess):
        agents_dir = tmp_path / "LaunchAgents"
        agents_dir.mkdir(parents=True)
        plist = agents_dir / "com.loadout.mac-123.plist"
        plist.write_text("<plist/>")
        monkeypatch.setattr(plat_mac, "_plist_path", lambda tid: agents_dir / f"com.loadout.{tid}.plist")

        plat_mac.unregister("mac-123")
        assert not plist.exists()

    def test_list_tasks_globs_launchagents(self, tmp_path, monkeypatch):
        agents_dir = tmp_path / "Library" / "LaunchAgents"
        agents_dir.mkdir(parents=True)
        (agents_dir / "com.loadout.task-a.plist").write_text("<plist/>")
        (agents_dir / "com.loadout.task-b.plist").write_text("<plist/>")
        (agents_dir / "com.other.plist").write_text("<plist/>")

        # Monkeypatch Path.home in the pathlib module used by platform_macos
        import pathlib
        monkeypatch.setattr(pathlib.Path, "home", classmethod(lambda cls: tmp_path))
        tasks = plat_mac.list_tasks()
        ids = {t["id"] for t in tasks}
        assert "task-a" in ids
        assert "task-b" in ids
        assert len(ids) == 2

    def test_calendar_interval_basic(self):
        ci = plat_mac._cron_to_calendar_interval("0 9 * * *")
        assert ci == {"Minute": 0, "Hour": 9}

    def test_calendar_interval_all_wildcards(self):
        ci = plat_mac._cron_to_calendar_interval("* * * * *")
        assert ci == {}


# ---------------------------------------------------------------------------
# 8. Platform: Linux
# ---------------------------------------------------------------------------

class TestPlatformLinux:
    def test_register_writes_units_and_calls_systemctl(self, tmp_path, monkeypatch, mock_lin_subprocess):
        unit_dir = tmp_path / "systemd" / "user"
        unit_dir.mkdir(parents=True)
        monkeypatch.setattr(plat_lin, "_systemd_dir", lambda: unit_dir)

        plat_lin.register("lin-123", "0 9 * * *", "my task")
        assert (unit_dir / "loadout-lin-123.timer").exists()
        assert (unit_dir / "loadout-lin-123.service").exists()
        # systemctl enable+now should have been called
        calls_text = str(mock_lin_subprocess.call_args_list)
        assert "enable" in calls_text

    def test_unregister_removes_units(self, tmp_path, monkeypatch, mock_lin_subprocess):
        unit_dir = tmp_path / "systemd" / "user"
        unit_dir.mkdir(parents=True)
        monkeypatch.setattr(plat_lin, "_systemd_dir", lambda: unit_dir)
        (unit_dir / "loadout-lin-123.timer").write_text("[Timer]")
        (unit_dir / "loadout-lin-123.service").write_text("[Service]")

        plat_lin.unregister("lin-123")
        assert not (unit_dir / "loadout-lin-123.timer").exists()
        assert not (unit_dir / "loadout-lin-123.service").exists()

    def test_list_tasks_globs_unit_dir(self, tmp_path, monkeypatch):
        unit_dir = tmp_path / "systemd" / "user"
        unit_dir.mkdir(parents=True)
        (unit_dir / "loadout-task-a.timer").write_text("[Timer]")
        (unit_dir / "loadout-task-b.timer").write_text("[Timer]")
        (unit_dir / "other.timer").write_text("[Timer]")
        monkeypatch.setattr(plat_lin, "_systemd_dir", lambda: unit_dir)

        tasks = plat_lin.list_tasks()
        ids = {t["id"] for t in tasks}
        assert "task-a" in ids
        assert "task-b" in ids
        assert len(ids) == 2

    def test_on_calendar_daily(self):
        result = plat_lin._cron_to_on_calendar("0 9 * * *")
        assert "09:00:00" in result

    def test_on_calendar_weekly(self):
        result = plat_lin._cron_to_on_calendar("0 9 * * 1")
        assert "Mon" in result

    def test_on_calendar_step(self):
        result = plat_lin._cron_to_on_calendar("*/15 * * * *")
        assert "*/15" in result


# ---------------------------------------------------------------------------
# 9. CLI integration tests (via main(argv=[...]) entry point)
# ---------------------------------------------------------------------------

class TestCLI:
    def test_cli_list_empty(self, capsys):
        rc = sched.main(["list"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "No scheduled tasks" in out

    def test_cli_add_and_list(self, monkeypatch, capsys):
        mock_mod = MagicMock()
        monkeypatch.setattr(sched, "_get_platform_module", lambda p=None: (mock_mod, "windows"))

        rc = sched.main(["add", "--name", "standup", "--cron", "0 9 * * 1", "--message", "Time to standup!"])
        assert rc == 0
        out = capsys.readouterr().out
        assert "Scheduled task created" in out

        rc2 = sched.main(["list"])
        assert rc2 == 0
        out2 = capsys.readouterr().out
        assert "standup" in out2

    def test_cli_add_invalid_cron_returns_1(self, monkeypatch, capsys):
        mock_mod = MagicMock()
        monkeypatch.setattr(sched, "_get_platform_module", lambda p=None: (mock_mod, "windows"))

        rc = sched.main(["add", "--name", "bad", "--cron", "0 9 * *", "--message", "x"])
        assert rc == 1

    def test_cli_remove(self, monkeypatch, capsys):
        mock_mod = MagicMock()
        monkeypatch.setattr(sched, "_get_platform_module", lambda p=None: (mock_mod, "windows"))

        rc_add = sched.main(["add", "--name", "x", "--cron", "0 9 * * *", "--message", "y"])
        assert rc_add == 0
        capsys.readouterr()

        task_id = sched._registry_load()["tasks"][0]["id"]
        rc_rm = sched.main(["remove", "--id", task_id])
        assert rc_rm == 0
        assert sched._registry_load()["tasks"] == []

    def test_cli_fire_internal(self, monkeypatch):
        """--fire <task_id> should call fire_handler and return 0."""
        called = []

        def fake_fire(tid):
            called.append(tid)

        monkeypatch.setattr(sched, "fire_handler", fake_fire)
        rc = sched.main(["--fire", "some-task-id"])
        assert rc == 0
        assert called == ["some-task-id"]


# ---------------------------------------------------------------------------
# 10. W2: Windows /TR quoting for paths with spaces
# ---------------------------------------------------------------------------

class TestWindowsQuoting:
    def test_register_tr_quoting_with_spaces(self, monkeypatch):
        """python_bin with spaces must be properly quoted in /TR argument (W2 fix)."""
        spaced_python = r"C:\Path With Spaces\python.exe"
        monkeypatch.setattr(plat_win.sys, "executable", spaced_python)

        captured = {}

        def fake_run(cmd, **kwargs):
            captured["cmd"] = cmd
            return MagicMock(stdout="", stderr="", returncode=0)

        monkeypatch.setattr(plat_win.subprocess, "run", fake_run)
        plat_win.register("task-abc", "0 9 * * *", "my task")

        cmd = captured["cmd"]
        tr_idx = cmd.index("/TR")
        tr_value = cmd[tr_idx + 1]
        # The spaced path must appear quoted inside the /TR value.
        assert spaced_python in tr_value or f'"{spaced_python}"' in tr_value
        # The full /TR value must include the module invocation.
        assert "extras.scheduling.scheduler" in tr_value
        assert "--fire" in tr_value


# ---------------------------------------------------------------------------
# 11. W3: Linux ExecStart quoting for paths with spaces
# ---------------------------------------------------------------------------

class TestLinuxQuoting:
    def test_write_service_quotes_spaced_python(self, tmp_path, monkeypatch):
        """python_bin with spaces must be quoted in ExecStart line (W3 fix)."""
        spaced_python = "/home/user/my python/bin/python3"
        monkeypatch.setattr(plat_lin.sys, "executable", spaced_python)
        monkeypatch.setattr(plat_lin, "_systemd_dir", lambda: tmp_path)

        plat_lin._write_service("lin-quoting-test")

        service_file = tmp_path / "loadout-lin-quoting-test.service"
        assert service_file.exists()
        content = service_file.read_text(encoding="utf-8")
        exec_line = next(l for l in content.splitlines() if l.startswith("ExecStart="))
        # The path with spaces must be quoted.
        assert f'"{spaced_python}"' in exec_line
