# extras/crossai — Cross-AI memory adapters

Bridges your Loadout/Superbrain knowledge graph into other AI assistants so
your memory follows you across ChatGPT, Gemini, Codex, and Grok.

## What it does

- Reads your Superbrain node summaries (frontmatter only — never bodies).
- Filters them per a per-target `share_policy.yaml` (domains, types, recency, exclude tags).
- Exports a target-specific blob:
  - **ChatGPT** → JSON file you upload to a Custom GPT's Knowledge panel
  - **Gemini** → `system_instruction` text you paste into Gemini Advanced / API
  - **Codex** → markdown context block to paste at the start of a Codex session
  - **Grok** → "Remember these about me" preface for Grok Memories

All exports go to `~/.claude/loadout/crossai/exports/`.

## Setup

No credentials required for the default manual-paste workflow.

Optional environment variable:

- `GEMINI_API_KEY` — enables `loadout crossai test --target gemini` to ping the
  live Gemini API. Get a key at [aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey).

## Usage

```bash
# Windows
.\scripts\crossai.ps1 list-targets
.\scripts\crossai.ps1 sync --target chatgpt --dry-run
.\scripts\crossai.ps1 sync --target chatgpt
.\scripts\crossai.ps1 show-policy --target gemini
.\scripts\crossai.ps1 edit-policy --target gemini

# macOS / Linux
./scripts/crossai.sh list-targets
./scripts/crossai.sh sync --target chatgpt
```

## Share policy

Each target has its own policy file at
`~/.claude/loadout/crossai/share_policy.<target>.yaml`. The default rejects nothing
tagged `secret` or `private` and caps each sync at 50 nodes within the last 90 days.

```yaml
target: chatgpt
domains: []                       # [] = all. Otherwise e.g. [cs, personal-ai]
types: []                         # [] = all. Otherwise e.g. [concept, decision]
max_recency_days: 90              # 0 = no recency limit
exclude_tags: [secret, private]
max_nodes_per_sync: 50
```

Edit interactively with `crossai edit-policy --target <name>` (uses `$EDITOR`).

## What gets exported

**Frontmatter only.** Node bodies (the markdown content between the frontmatter
delimiters) are never read or transmitted. Only the structured summary lines:

- `id`
- `type`
- `domain`
- `summary`
- `tags` (for filtering, not exported)
- `updated` (for recency, not exported)

This is a strict v2 invariant.

## Sync log

Every sync attempt is appended to
`~/.claude/loadout/crossai/sync_log.jsonl` with target, count, success flag, and
human-readable message. Inspect with any JSONL viewer.

## Privacy contract

- All inference (what to include) runs locally.
- No telemetry, no analytics, no cloud relay.
- Exports are written to disk — you control upload.

## Troubleshooting

Run `loadout doctor` (from the repo root scripts/) to verify the manifest and
plugin state. Crossai-specific checks aren't yet in the doctor module — that's
a v2.0.1 polish task.

If `sync --target gemini` reports "API unreachable", check:

1. `$env:GEMINI_API_KEY` (PowerShell) / `$GEMINI_API_KEY` (Unix) is exported in
   the same shell.
2. The key has the Generative Language API enabled in Google Cloud.
3. Network egress to `generativelanguage.googleapis.com` isn't blocked.
