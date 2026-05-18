#!/usr/bin/env bash
# extras/proactive/session_start_hook.sh
# Claude Code SessionStart hook (Unix) — injects pending reminders as additionalContext.

cat > /dev/null  # Discard stdin

QUEUE="$HOME/.claude/loadout/checkin_queue.jsonl"

if [ ! -f "$QUEUE" ]; then
    exit 0
fi

LOCK="$QUEUE.lock"
DEADLINE=$(($(date +%s) + 5))
while ! (set -C; echo $$ > "$LOCK") 2>/dev/null; do
    if [ "$(date +%s)" -gt "$DEADLINE" ]; then
        rm -f "$LOCK"
    fi
    sleep 0.005
done
trap 'rm -f "$LOCK"' EXIT

NOW="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
TMP="$QUEUE.tmp"

# Collect pending entries (scheduled_for <= now, fired == false)
# Uses Python for reliable JSON + atomic rewrite — no jq dependency
python3 - "$QUEUE" "$NOW" "$TMP" <<'PYEOF'
import sys, json, os

queue_path = sys.argv[1]
now_str = sys.argv[2]
tmp_path = sys.argv[3]

entries = []
with open(queue_path, encoding="utf-8") as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            pass

pending = [e for e in entries if not e.get("fired", False) and e.get("scheduled_for", "") <= now_str]
to_fire = pending[:5]
fired_ids = {e["id"] for e in to_fire}

if not to_fire:
    sys.exit(0)

messages = " | ".join(e["message"] for e in to_fire)
text = "PROACTIVE CHECK-IN: " + messages
out = {"hookSpecificOutput": {"additionalContext": text}}
print(json.dumps(out))

# Mark fired atomically
for e in entries:
    if e.get("id") in fired_ids:
        e["fired"] = True

with open(tmp_path, "w", encoding="utf-8") as f:
    for e in entries:
        f.write(json.dumps(e, separators=(",", ":")) + "\n")

os.replace(tmp_path, queue_path)
PYEOF
