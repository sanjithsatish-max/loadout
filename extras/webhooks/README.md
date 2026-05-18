# extras/webhooks — Outbound messaging bridges

Lets Loadout text you on Telegram, Discord, or SMS (via Twilio). All bridges are
**outbound only** in v2 — inbound (you reply, Claude reads) ships in v2.1.

## What it does

- Exposes a queue at `~/.claude/loadout/webhooks/queue.jsonl`.
- Sanitizes every message through `installer/_sanitize.py` (defense in depth —
  same regex used by the v1.5 dashboard POST endpoint).
- The `daemon` reads the queue every N seconds and dispatches via the chosen
  bridge.
- All HTTP uses `urllib.request` from the standard library — zero third-party
  HTTP deps.

## Setup

### Telegram

```bash
export TELEGRAM_BOT_TOKEN="<bot token from @BotFather>"
export TELEGRAM_CHAT_ID="<your chat id>"
```

To find your chat id: message your bot, then visit
`https://api.telegram.org/bot<TOKEN>/getUpdates`.

### Discord

```bash
export DISCORD_WEBHOOK_URL="https://discord.com/api/webhooks/.../..."
```

Create a webhook in `Channel Settings → Integrations → Webhooks`.

### SMS (Twilio)

```bash
export TWILIO_ACCOUNT_SID="ACxxxxxxxx"
export TWILIO_AUTH_TOKEN="<auth token>"
export TWILIO_FROM="+15551234567"   # your Twilio number
export TWILIO_TO="+15557654321"     # destination
```

## Usage

```bash
# One-shot send (bypasses queue)
loadout webhooks send --to telegram --message "hello"

# Queue a message for the daemon to send
loadout webhooks enqueue --to discord --message "scheduled note"

# Print queue contents
loadout webhooks list

# Verify credentials without sending
loadout webhooks test --to sms

# Run the dispatcher in the foreground (Ctrl-C to stop)
loadout webhooks daemon
```

## Trust boundary

The webhook queue is a write-once-read-many channel that flows INTO external
messaging platforms — not back into Claude's context. That keeps the
prompt-injection surface separate from v1.5's dashboard POST (which DOES feed
Claude). All messages still pass through `sanitize_or_raise()` for consistency.

If you build a v2.1 inbound bridge, treat ALL inbound text as untrusted external
content — apply the same scan + flag pipeline used by the global
`web-safety` skill.

## Limits

| Platform | Max length | Notes |
|---|---|---|
| Telegram | 4096 chars | Truncated with `…` if longer |
| Discord  | 2000 chars | Truncated with `…` if longer |
| SMS      | 1600 chars | Twilio splits on its end above 160 |

## Daemon config

`~/.claude/loadout/webhooks/daemon_config.yaml`:

```yaml
interval: 30   # seconds between polls (min 1)
```

Missing or invalid → defaults to 30s.

## Failure handling

Every send result is recorded on the queue entry — `sent: true` plus `sent_at`
on success, or `error: <message>` on failure. The daemon never deletes entries;
inspect `queue.jsonl` directly if you need to retry by hand.
