# Adaptive Setup

The Loadout wizard does not assume a blank machine. Before installing anything, it reads your existing Claude Code configuration and adapts.

## What the wizard detects

**1. Existing `~/.claude/settings.json`**

If present, the wizard reads it before touching anything. A timestamped+PID-suffixed backup is created:

```
~/.claude/settings.json.loadout-backup-20260516-143200-12345
```

The backup is never deleted — not by update, not by uninstall. It is your recovery path.

**2. Already-installed plugins**

The wizard checks `~/.claude/loadout/manifest.json`. If a component (e.g. `superbrain`) already appears in `components[]`, the installer skips re-clone. Re-running `python -m installer` is safe and idempotent.

**3. Existing hooks**

Settings merge is additive. The merge logic:

- Keys absent in your current `settings.json`: added.
- List-valued keys (e.g. `hooks.Stop`): Loadout's entries are appended; duplicates are deduplicated by their string representation.
- Dict-valued keys: recurse with the same rules.
- Scalar keys already present: **never overwritten**. Your existing values win.

Each hook entry injected by Loadout carries a `_loadout_id` field used as a dedupe key. If you re-run the installer, the same hook will not appear twice.

## Wizard output examples

### Blank machine

```
[ 2/6 ] Detecting existing setup
  No ~/.claude/settings.json found — will create fresh.
  No manifest found — fresh install.
  Backup: none needed.
```

```
[ Installing ]
  + Backup: skipped (no prior settings.json)
  + Plugin: superbrain  (git clone @ main)
  + Plugin: centcom     (git clone @ main)
  + Skill:  critical-thinking   (bundled)
  + Skill:  web-safety          (bundled)
  + Skill:  graphify            (bundled)
  + Skill:  auto-invoke         (bundled)
  + Bundle: developer           (6 components)
  + Extra:  proactive           (hooks merged)
  + Extra:  dashboard           (no install — launch manually)
  + Extra:  persona             (template written)
  Manifest written: ~/.claude/loadout/manifest.json
  Done in 4m 12s.
```

### Machine with existing Claude Code config

```
[ 2/6 ] Detecting existing setup
  Found ~/.claude/settings.json — will merge additively.
  Existing hooks: 3 (Stop x1, UserPromptSubmit x2) — all preserved.
  Found manifest: superbrain already installed — will skip re-clone.
  Backup: ~/.claude/settings.json.loadout-backup-20260516-143200-12345
```

```
[ Installing ]
  + Backup: ~/.claude/settings.json.loadout-backup-20260516-143200-12345
  = Plugin: superbrain  (already in manifest — skipped)
  + Plugin: centcom     (git clone @ main)
  + Skill:  critical-thinking   (bundled)
  + Skill:  web-safety          (bundled)
  + Skill:  graphify            (bundled)
  + Skill:  auto-invoke         (bundled)
  + Bundle: developer           (6 components)
  + Extra:  proactive           (2 hooks merged, 1 already present — skipped)
  + Extra:  dashboard           (no install — launch manually)
  + Extra:  persona             (template written)
  Manifest written: ~/.claude/loadout/manifest.json
  Done in 2m 38s. (superbrain clone skipped)
```

## Restoring from backup

If anything goes wrong:

```bash
# macOS/Linux
cp ~/.claude/settings.json.loadout-backup-TIMESTAMP-PID ~/.claude/settings.json
```

```powershell
# Windows
Copy-Item "$env:USERPROFILE\.claude\settings.json.loadout-backup-TIMESTAMP-PID" `
          "$env:USERPROFILE\.claude\settings.json"
```

Or use the uninstall script, which restores the backup automatically:

```bash
bash scripts/uninstall.sh        # macOS/Linux
powershell -File scripts/uninstall.ps1   # Windows
```

The uninstall script never deletes the backup file — it copies it back and leaves the backup in place.
