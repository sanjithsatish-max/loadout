# Loadout: one-command Claude Code installer.

A single wizard that installs Superbrain persistent memory, Centcom skill-forcing, curated role bundles, and optional extras (dashboard, proactive reminders, persona template) into a working Claude Code setup in under 15 minutes.

## Demo

[60-second demo storyboard →](docs/60-second-demo.md)

_Video coming at publish time. See the storyboard for the shot list and voiceover script._

## Install

**Windows (PowerShell):**
```powershell
git clone https://github.com/sanjithsatish-max/loadout.git
cd loadout
pip install -r requirements.txt
python -m installer
```

**macOS/Linux:**
```bash
git clone https://github.com/sanjithsatish-max/loadout.git
cd loadout
pip install -r requirements.txt
python3 -m installer
```

The wizard runs interactively (~5 minutes), then installs in the background (~10 minutes depending on network).

## What you get

After the wizard completes:

- **Superbrain** — persistent memory vault across Claude Code sessions (`~/.claude/plugins/superbrain`)
- **Centcom** — forcing layer that routes prompt classes to the right skills automatically (`~/.claude/plugins/centcom`)
- **Core skills** — `critical-thinking`, `web-safety`, `graphify`, `auto-invoke` always installed
- **Role bundle** — one of: `developer`, `writer`, `researcher`, `generalist` (wizard picks)
- **Dashboard** — read-only status UI at `http://localhost:8770` (optional, wizard-toggled)
- **Proactive reminders** — Stop hook + SessionStart queue fires pending check-ins (optional, wizard-toggled)
- **Persona template** — a `CLAUDE.md` skeleton written to `~/.claude/loadout/persona/CLAUDE.md.template`; you copy it to `~/.claude/CLAUDE.md` yourself to preserve your existing prompt (optional, wizard-toggled)
- **Manifest** at `~/.claude/loadout/manifest.json` — tracks every installed component for update/uninstall
- **Settings backup** at `~/.claude/settings.json.loadout-backup-<timestamp>-<pid>` — restore at any time

## Who this is for

Claude Code users and adjacent prosumers who want a complete personal-AI setup without assembling 30 components by hand.

Not mass-market. Not for non-developers. Assumes you already have Claude Code installed and know what skills and hooks are.

## What this is NOT

- Not a new AI model. Claude does all inference; Loadout just wires the config.
- Not a hosted service. Everything runs on your machine. No accounts, no telemetry.
- Not a competing IDE. Wraps the existing `claude` CLI without modifying it.
- Not a plugin store. Loadout ships a curated, tested set — not a marketplace.

## Prerequisites

- Python 3.11+
- `git` on PATH
- `claude` CLI installed (Anthropic's Claude Code)

## Customization

See [docs/customizing.md](docs/customizing.md) for the full guide. Quick pointers:

- **Role bundles** are in `bundles/<role>.yaml` — add components, re-run `python -m installer` (idempotent).
- **Auto-invoke patterns** are in `~/.claude/skills/auto-invoke/patterns.yaml` — that file (owned by Centcom) is the source of truth for which skills fire on which prompts. Edit it directly; no Loadout re-install needed.
- **Write a new extra** — see the extra contract in `docs/customizing.md`; any component with `settings_additions.json` and a `{{LOADOUT_CLAUDE_HOME}}` placeholder will be picked up by the installer.

## Update / Uninstall

```bash
# Windows
powershell -File scripts/update.ps1
powershell -File scripts/uninstall.ps1

# macOS/Linux
bash scripts/update.sh
bash scripts/uninstall.sh
```

Health check (diagnose any issues):

```bash
# Windows
powershell -File scripts/doctor.ps1

# macOS/Linux
bash scripts/doctor.sh
```

See [docs/troubleshooting.md](docs/troubleshooting.md) if doctor reports errors.

## License

MIT — see [LICENSE](LICENSE).

Copyright 2026 Sanjith Satish.

## Co-author note

Built with Claude. Commits co-authored per Anthropic's transparency guidance.
