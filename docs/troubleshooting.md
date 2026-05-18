# Troubleshooting

Run the doctor command first for any issue — it covers most common problems and gives structured output:

```bash
bash scripts/doctor.sh                   # macOS/Linux
powershell -File scripts/doctor.ps1      # Windows
```

Doctor exits 0 (all OK), 1 (warnings), or 2 (errors). Read the `[ERR]` and `[WARN]` lines for the specific failing check.

---

## Wizard reports missing Python / git / claude

**Symptom:** Wizard exits immediately with:
```
[ERR] Prerequisites failed: python>=3.11 not found
```
or similar for `git` or `claude`.

**Diagnostic:**
```bash
python --version        # or python3 --version
git --version
claude --version
```

**Likely causes:**
- Python 3.11 not installed, or an older version is on PATH ahead of 3.11.
- `git` not installed or not on PATH.
- `claude` CLI not installed (requires a separate Anthropic install).

**Fix steps:**
1. Install the missing prerequisite from the official source.
2. Verify it appears on PATH: `which git` (Unix) or `Get-Command git` (PowerShell).
3. On Windows, restart your terminal after PATH changes — the current shell does not pick up changes.
4. Re-run `python -m installer`.

---

## Settings.json merge conflict

**Symptom:** Installer prints a warning about a key it could not merge, or your existing Claude Code behavior changes unexpectedly after install.

**Diagnostic:**
```bash
bash scripts/doctor.sh
```
Look for `[WARN]` lines about settings.json.

**Likely causes:**
- A scalar value Loadout expected to be a list is set to a different type in your existing config.
- A hook with the same `_loadout_id` was already present from a previous manual install.

**Fix steps:**
1. Compare your current `~/.claude/settings.json` against the backup: `diff ~/.claude/settings.json ~/.claude/settings.json.loadout-backup-*`
2. The merge is additive and never overwrites scalars — Loadout's additions will be present, but your existing values take precedence.
3. If something looks wrong, restore the backup and re-run with `--dry-run` (not yet in v1 — v1.5 enhancement): `cp ~/.claude/settings.json.loadout-backup-<ts>-<pid> ~/.claude/settings.json`
4. File an issue with the diff output if the merge behavior is surprising.

---

## Plugin git clone fails (network / auth / 404)

**Symptom:** Installer prints:
```
[ERR] Plugin superbrain: git clone failed (exit 128)
```

**Diagnostic:**
```bash
git clone https://github.com/sanjithsatish-max/superbrain-plugin.git /tmp/test-clone
```

**Likely causes:**
- No internet connection or DNS failure.
- GitHub rate limit (unauthenticated clones are limited; run `git config --global credential.helper` to check).
- Repository does not exist yet (publishing is a separate step from building).
- Corporate proxy blocking raw GitHub access.

**Fix steps:**
1. Test the clone directly (command above).
2. If auth: `git config --global credential.helper store` and provide a PAT.
3. If proxy: set `HTTPS_PROXY` before running the installer.
4. The manifest records partially completed installs — re-running the installer is safe and will retry only the failed components.

---

## Hook never fires (suspect Claude Code config)

**Symptom:** Auto-invoke patterns or proactive reminders appear installed but never trigger.

**Diagnostic:**
```bash
bash scripts/doctor.sh
```
Look for `[ERR]` lines about hook paths. Then run the centcom audit tool:

```powershell
powershell -File ~/.claude/skills/auto-invoke/tools/audit.ps1 -Last 10
```

**Likely causes:**
- Hook command path contains spaces or backslashes that were not correctly escaped during install (Windows-specific).
- `{{LOADOUT_CLAUDE_HOME}}` placeholder was not resolved — check `~/.claude/settings.json` for the literal string `{{LOADOUT_CLAUDE_HOME}}`.
- Claude Code version does not support the hook type used (check `claude --version`).
- Hook is present in settings.json but the script file it points to is missing.

**Fix steps:**
1. Open `~/.claude/settings.json` and find the hook entry — verify the `command` path resolves to an existing file.
2. If `{{LOADOUT_CLAUDE_HOME}}` appears literally: re-run the installer. The template substitution step failed.
3. Run the hook script manually in a terminal to see its output: `powershell -File <path>` or `bash <path>`.
4. Check `claude doctor` (Anthropic's own CLI doctor) for Claude Code-level config issues.

---

## Dashboard port 8770 in use

**Symptom:** Running the dashboard errors with:
```
[Errno 98] Address already in use: ('127.0.0.1', 8770)
```

**Diagnostic:**
```bash
# macOS/Linux
lsof -i :8770

# Windows
netstat -ano | findstr :8770
```

**Likely causes:**
- A previous dashboard process is still running.
- Another application is using port 8770.

**Fix steps:**
1. Kill the existing process: `kill <PID>` (Unix) or `Stop-Process -Id <PID>` (PowerShell).
2. Or run the dashboard on a different port: `python -m extras.dashboard.server --port 8771` (port flag is a v1.5 enhancement — in v1, edit `extras/dashboard/server.py` to change the default).
3. The dashboard is not started automatically — it must be started manually per session.

---

## How do I revert to before Loadout?

**Symptom:** You want to undo the install completely.

**Steps:**

Option 1 — Use the uninstall script (recommended):

```bash
bash scripts/uninstall.sh                    # macOS/Linux
powershell -File scripts/uninstall.ps1       # Windows
```

This: restores your settings backup, removes `~/.claude/loadout/`, removes plugin directories listed in the manifest. The backup file itself is preserved.

Option 2 — Manual restore:

```bash
# macOS/Linux
cp ~/.claude/settings.json.loadout-backup-<ts>-<pid> ~/.claude/settings.json
rm -rf ~/.claude/loadout/
rm -rf ~/.claude/plugins/superbrain/
rm -rf ~/.claude/plugins/centcom/
```

```powershell
# Windows
Copy-Item "$env:USERPROFILE\.claude\settings.json.loadout-backup-<ts>-<pid>" `
          "$env:USERPROFILE\.claude\settings.json"
Remove-Item -Recurse -Force "$env:USERPROFILE\.claude\loadout"
Remove-Item -Recurse -Force "$env:USERPROFILE\.claude\plugins\superbrain"
Remove-Item -Recurse -Force "$env:USERPROFILE\.claude\plugins\centcom"
```

Skills installed under `~/.claude/skills/` can be removed individually if needed — check `~/.claude/loadout/manifest.json` for the full component list before the manifest is deleted.

---

## How do I debug the Centcom auto-invoke layer?

**Symptom:** A skill you expect to fire automatically is not firing, or is firing on the wrong prompts.

**Diagnostic:**

```powershell
# Audit last 10 classifications
powershell -File ~/.claude/skills/auto-invoke/tools/audit.ps1 -Last 10

# Test a specific prompt against all patterns
powershell -File ~/.claude/skills/auto-invoke/tools/audit.ps1 -Prompt "your prompt text here"
```

**Likely causes:**
- The prompt does not match the regex in `patterns.yaml`.
- The skill ID in `patterns.yaml` does not match the installed skill's directory name.
- The `UserPromptSubmit` hook that runs the classifier is not in `~/.claude/settings.json`.

**Fix steps:**
1. Check `~/.claude/settings.json` for a `UserPromptSubmit` hook pointing to the auto-invoke classifier.
2. Run `doctor.sh` — it checks whether centcom log directories exist (a proxy for whether the hook has fired at all).
3. Edit `~/.claude/skills/auto-invoke/patterns.yaml` to adjust the regex. Changes take effect immediately on the next prompt — no restart needed.
4. The classification log is at `~/.claude/skills/auto-invoke/log/classifications.jsonl` — tail it to see raw output.
