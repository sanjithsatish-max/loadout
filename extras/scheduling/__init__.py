"""
extras/scheduling — OS-level scheduling for Loadout v1.5.

Registers recurring reminders via the native OS scheduler (schtasks,
launchctl, or systemd) and enqueues them into the v1 checkin_queue.jsonl
when they fire.  The existing v1 SessionStart hook handles delivery.
"""
