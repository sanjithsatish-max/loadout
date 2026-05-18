#!/usr/bin/env bash
# extras/proactive/stop_hook.sh
# Claude Code Stop hook (Unix) — appends a session-followup reminder.
# jq-free; constructs JSON manually. Must exit within 200ms.

# Discard stdin
cat > /dev/null

QUEUE="$HOME/.claude/loadout/checkin_queue.jsonl"
QUEUE_DIR="$(dirname "$QUEUE")"
mkdir -p "$QUEUE_DIR"

LOCK="$QUEUE.lock"
DEADLINE=$(($(date +%s) + 5))
while ! (set -C; echo $$ > "$LOCK") 2>/dev/null; do
    if [ "$(date +%s)" -gt "$DEADLINE" ]; then
        rm -f "$LOCK"
    fi
    sleep 0.005
done
trap 'rm -f "$LOCK"' EXIT

SCHEDULED="$(date -u +"%Y-%m-%dT%H:%M:%SZ" -d "+6 hours" 2>/dev/null || date -u -v+6H +"%Y-%m-%dT%H:%M:%SZ")"
ID="$(uuidgen 2>/dev/null || cat /proc/sys/kernel/random/uuid 2>/dev/null || python3 -c 'import uuid; print(uuid.uuid4())')"

LINE="{\"id\":\"$ID\",\"scheduled_for\":\"$SCHEDULED\",\"kind\":\"session_followup\",\"message\":\"Time to check in on your previous Claude session.\",\"fired\":false}"
printf '%s\n' "$LINE" >> "$QUEUE"
