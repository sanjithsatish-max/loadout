# Customizing Loadout

## Add a skill to a bundle

Edit `bundles/<role>.yaml` and add a component entry:

```yaml
components:
  - kind: skill
    id: my-new-skill
    source: bundled
```

Then re-run the installer. It is idempotent — only components not already in the manifest are installed:

```bash
python -m installer      # Windows
python3 -m installer     # macOS/Linux
```

For a git-hosted skill (not bundled in this repo):

```yaml
components:
  - kind: skill
    id: my-external-skill
    source: "git+https://github.com/you/my-skill.git"
    ref: "v1.0.0"
```

## Add an auto-invoke pattern

Auto-invoke patterns live in `~/.claude/skills/auto-invoke/patterns.yaml` — that is a Centcom file, not a Loadout repo file. Edit it directly:

```yaml
- id: my-pattern
  pattern: "regex matching your prompt class"
  force:
    - my-skill-id
  priority: 50
  reason: "Why this fires"
```

No Loadout re-install needed. The `UserPromptSubmit` hook reads `patterns.yaml` on every prompt. To test a pattern:

```powershell
powershell -File ~/.claude/skills/auto-invoke/tools/audit.ps1 -Prompt "your test prompt"
```

See the `patterns.yaml` comments for the full field spec.

## Write your own extra

An extra is any component with `kind: extra` in a bundle YAML. The installer looks for a `settings_additions.json` file in the extra's directory and merges it into `~/.claude/settings.json` using the same additive logic as the core install.

Minimum structure for a custom extra:

```
extras/my-extra/
├── __init__.py
├── settings_additions.json
└── (any scripts/templates your extra needs)
```

`settings_additions.json` must be valid `~/.claude/settings.json` structure. Use `{{LOADOUT_CLAUDE_HOME}}` as a placeholder wherever the resolved Claude home path is needed — the installer substitutes it at install time:

```json
{
  "hooks": {
    "Stop": [
      {
        "_loadout_id": "my-extra-stop-hook",
        "command": "powershell -File {{LOADOUT_CLAUDE_HOME}}\\loadout\\my-extra\\stop_hook.ps1"
      }
    ]
  }
}
```

The `_loadout_id` field is the dedupe key — re-running the installer will not add the hook a second time if the same `_loadout_id` already exists in `settings.json`.

## Swap the role bundle after install

Run the update script with the new bundle ID:

```bash
bash scripts/update.sh          # macOS/Linux
powershell -File scripts/update.ps1    # Windows
```

The update script re-reads the manifest and checks for new components. To force a different bundle: edit `~/.claude/loadout/manifest.json` — change the `bundles[]` entry to the new bundle ID, then re-run the installer. The installer will install components from the new bundle that are not already in `components[]`.

## Disable a hook without uninstalling

Every Loadout-installed hook has a `_loadout_id` field. To disable one, comment it out in `~/.claude/settings.json`:

```json
{
  "hooks": {
    "Stop": [
      {
        "_loadout_id": "proactive-stop-hook",
        "command": "...",
        "_disabled": true
      }
    ]
  }
}
```

Claude Code ignores hook entries with unrecognized keys, so adding `_disabled` has no effect — you need to actually remove or comment the entry. The safe approach is to delete the hook object from the array. If you re-run the installer, it will see the `_loadout_id` is absent and re-add the hook. To permanently suppress a hook, keep it commented but also add its `_loadout_id` to a local blocklist (not yet automated in v1 — v1.5 enhancement).
