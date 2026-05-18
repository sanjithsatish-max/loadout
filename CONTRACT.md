# Loadout v1 Internal Contracts

This file pins the shared interfaces W1 and W2 components both depend on.
It is the source of truth during parallel build. Anything not pinned here is
the implementing agent's discretion.

Status: **frozen for W1+W2 parallel build (2026-05-16)**. Changes after this
point require updating both sides + the adversarial-review checklist.

---

## 1. Manifest file location

`~/.claude/loadout/manifest.json`

Created/owned by `installer/manifest.py`. Consumed by `installer/bundle_install.py`,
`scripts/update.*`, `scripts/uninstall.*`, `scripts/doctor.*`.

## 2. Manifest schema

```json
{
  "loadout_version": "1.0.0",
  "installed_at": "2026-05-16T14:32:00Z",
  "updated_at": "2026-05-16T14:32:00Z",
  "platform": "windows" | "darwin" | "linux",
  "claude_home": "C:\\Users\\sanji\\.claude",
  "settings_backup": "C:\\Users\\sanji\\.claude\\settings.json.loadout-backup-20260516-143200-12345",
  "bundles": [
    {
      "id": "core",
      "version": "1.0.0",
      "installed_at": "2026-05-16T14:32:00Z"
    },
    {
      "id": "developer",
      "version": "1.0.0",
      "installed_at": "2026-05-16T14:32:00Z"
    }
  ],
  "components": [
    {
      "kind": "plugin",
      "id": "superbrain",
      "source": "git+https://github.com/sanjithsatish-max/superbrain-plugin.git",
      "ref": "v1.0.0",
      "install_path": "C:\\Users\\sanji\\.claude\\plugins\\superbrain",
      "installed_at": "2026-05-16T14:32:00Z"
    },
    {
      "kind": "skill",
      "id": "critical-thinking",
      "source": "bundled",
      "install_path": "C:\\Users\\sanji\\.claude\\skills\\critical-thinking",
      "installed_at": "2026-05-16T14:32:00Z"
    }
  ],
  "extras_enabled": ["proactive", "dashboard", "persona"],
  "wizard_answers": {
    "role": "developer",
    "domains": ["ml", "design"],
    "council_budget": "standard"
  }
}
```

### Field rules

- All timestamps: ISO 8601 with `Z` (UTC).
- `loadout_version`: semver string. v1 series uses `1.x.x`.
- `platform`: literal `"windows"`, `"darwin"`, or `"linux"`. Detect via `sys.platform`.
- `claude_home`: absolute path; `~/.claude` resolved.
- `settings_backup`: absolute path or `null` if no prior settings.json existed.
- `bundles[].id`: matches a `bundles/<id>.yaml` filename stem (`core`, `developer`,
  `writer`, `researcher`, `generalist`).
- `components[].kind`: one of `"plugin" | "skill" | "agent" | "hook" | "extra"`.
- `components[].source`: either `"bundled"` (shipped in this repo) or a
  `git+https://...` URL (cloned at install time).
- `components[].ref`: tag/branch/commit pinned for the install. `null` for `bundled`.
- `extras_enabled`: subset of `["proactive", "dashboard", "persona"]`. Voice/webhook
  are v1.5/v2 and MUST NOT appear here in v1.

## 3. Manifest API (manifest.py — owned by W1 agent)

```python
# installer/manifest.py

from pathlib import Path
from typing import Literal, TypedDict

ComponentKind = Literal["plugin", "skill", "agent", "hook", "extra"]

class Component(TypedDict):
    kind: ComponentKind
    id: str
    source: str           # "bundled" or "git+https://..."
    ref: str | None
    install_path: str
    installed_at: str     # ISO 8601 Z

class Bundle(TypedDict):
    id: str
    version: str
    installed_at: str

# Public API — W2 imports these:

def manifest_path() -> Path: ...
    # Returns Path to ~/.claude/loadout/manifest.json. Creates parent dir if missing.

def load() -> dict | None: ...
    # Returns parsed manifest or None if not yet installed.

def init(platform: str, claude_home: Path, settings_backup: Path | None,
         wizard_answers: dict) -> dict: ...
    # Creates a fresh manifest with empty bundles[]/components[]. Returns it.
    # Persists to disk via save().

def add_component(manifest: dict, component: Component) -> dict: ...
    # Appends to components[]. Updates updated_at. Returns mutated manifest.
    # Does NOT save() — caller controls write batching.

def add_bundle(manifest: dict, bundle: Bundle) -> dict: ...
    # Same shape as add_component but for bundles[].

def save(manifest: dict) -> None: ...
    # Atomic write: temp file + os.replace. JSON, indent=2, sort_keys=False.

def is_installed(component_id: str) -> bool: ...
    # Quick check: does components[] contain this id?
```

**Contract obligations for the W1 agent:**

- All public functions have type hints + docstrings.
- `save()` MUST be atomic (write to `.tmp`, then `os.replace`) to survive crashes
  mid-write.
- `load()` returns `None` (not raises) if manifest missing — fresh-install case.
- No global state; functions are pure where possible.

## 4. Settings merge API (settings_merge.py — owned by W1 agent)

```python
# installer/settings_merge.py

from pathlib import Path

def settings_path(claude_home: Path) -> Path: ...
    # Returns claude_home / "settings.json".

def backup(claude_home: Path) -> Path | None: ...
    # If settings.json exists, copies to settings.json.loadout-backup-<ts>.
    # Returns the backup path. Returns None if no prior settings.json.

def merge(claude_home: Path, additions: dict) -> dict: ...
    # Additive merge: for each top-level key in `additions`,
    #   - if absent in current settings.json: copy in
    #   - if present and list-valued: append additions to existing (dedupe by str repr)
    #   - if present and dict-valued: recurse
    #   - if present and scalar: PRESERVE existing (never overwrite user values)
    # Writes the merged result back. Returns the merged dict.
```

**Contract obligations:**

- `merge()` is idempotent: running twice with the same `additions` yields the same
  final file (no duplicate hook entries, no compounding lists).
- `merge()` writes UTF-8 without BOM, indent=2, preserving key order where possible.
- If `claude_home / "settings.json"` is missing, treat as `{}`.

## 5. Bundle YAML schema (W2 agent)

```yaml
# bundles/<id>.yaml
id: developer                         # matches filename stem
display_name: "Developer"
description: "Coder, reviewer, orchestrator + adversarial review."
version: "1.0.0"
components:
  - kind: plugin
    id: superbrain
    source: "git+https://github.com/sanjithsatish-max/superbrain-plugin.git"
    ref: "v1.0.0"
  - kind: plugin
    id: centcom
    source: "git+https://github.com/sanjithsatish-max/centcom.git"
    ref: "v1.0.0"
  - kind: skill
    id: critical-thinking
    source: bundled                   # ships inside this repo under skills/
  - kind: agent
    id: agent-coder
    source: bundled
  # ... etc
```

**Five bundle files required in v1:** `core.yaml`, `developer.yaml`, `writer.yaml`,
`researcher.yaml`, `generalist.yaml`. `core` is always installed; the wizard picks
exactly one of the other four.

## 6. Bundle install API (bundle_install.py — owned by W2 agent)

```python
# installer/bundle_install.py

from pathlib import Path
from . import manifest as manifest_mod   # W1 contract above

def load_bundle(bundle_id: str) -> dict: ...
    # Reads bundles/<bundle_id>.yaml and returns parsed dict.
    # Raises FileNotFoundError if the bundle file is missing.

def install_bundle(bundle_id: str, claude_home: Path,
                   manifest: dict, dry_run: bool = False) -> dict: ...
    # For each component in the bundle:
    #   - if kind == "plugin": git clone source @ ref into ~/.claude/plugins/<id>
    #   - if kind == "skill"/"agent": copy from this repo's bundled/ tree into
    #     ~/.claude/skills/<id> or ~/.claude/agents/<id>
    #   - if kind == "hook"/"extra": delegate to settings_merge.merge()
    #   - Skip components already in manifest (idempotent re-install).
    #   - Append to manifest via manifest_mod.add_component()
    # Returns the mutated manifest. Caller saves.
    # dry_run=True logs intent without executing.
```

**Contract obligations:**

- Idempotent: re-running an install must not duplicate, fail, or corrupt state.
- Errors are logged to stderr and raised; partial state in manifest is acceptable
  if a later component fails (manifest is the recovery log).
- No direct mutation of settings.json — always go through `settings_merge.merge()`.

## 7. Wizard contract (wizard.py — owned by W1 agent)

The wizard is the ENTRY POINT. It calls into the modules above. It does NOT
import from bundle_install directly — wiring those together is `installer/__main__.py`
work in W2.

Wizard returns a `wizard_answers` dict matching the schema in §2.

```python
def run() -> dict: ...
    # Interactive 6-question flow per README §"v1 Wizard Flow".
    # Returns {
    #   "role": "developer" | "writer" | "researcher" | "generalist",
    #   "domains": list[str],
    #   "extras": {"proactive": bool, "dashboard": bool, "persona": bool},
    #   "council_budget": "conservative" | "standard" | "aggressive",
    # }
```

## 8. Dashboard contract (extras/dashboard/ — owned by W3 agent)

The dashboard is a **read-only** FastAPI app on `http://localhost:8770`. It NEVER
writes to `~/.claude/`, the manifest, or any superbrain/centcom file. It reads:

- `~/.claude/loadout/manifest.json` (via `installer.manifest.load()`)
- `~/.claude/skills/auto-invoke/log/classifications.jsonl` (centcom classifier log)
- `~/.claude/skills/auto-invoke/log/invocations.jsonl` (centcom invocations log)
- `~/superbrain/` directory (markdown nodes, treated as read-only)

### Endpoints

| Method | Path | Returns |
|---|---|---|
| GET | `/` | HTML index page with tab nav to the four views |
| GET | `/api/manifest` | The loaded manifest dict, or `{"installed": false}` if missing |
| GET | `/api/classifications?limit=50` | Last N centcom classifications, newest first |
| GET | `/api/invocations?limit=50` | Last N forced invocations with outcomes |
| GET | `/api/superbrain/nodes?domain=cs&type=concept&limit=50` | List of superbrain node summaries (parsed frontmatter only — never node bodies) |
| GET | `/healthz` | `{"ok": true}` for liveness checks |

### Files to produce

```
extras/dashboard/
├── __init__.py
├── app.py               # FastAPI app factory; all routes
├── readers.py           # Pure functions: read_manifest(), tail_jsonl(path, limit), list_superbrain(...)
├── templates/
│   └── index.html       # Single-file Jinja template — 4 tabs (manifest / classifications / invocations / superbrain)
├── static/
│   └── style.css        # Minimal, dark-theme, monospace-heavy
└── server.py            # `python -m extras.dashboard.server` entry point
```

`tests/test_dashboard.py` — uses FastAPI's `TestClient`:
- `/healthz` returns 200 + `{"ok": true}`.
- `/api/manifest` returns `{"installed": false}` when manifest missing.
- `/api/manifest` returns parsed manifest when present (use `tmp_path` + monkeypatch).
- `/api/classifications` returns empty list when log missing (don't 500).
- `/api/classifications` returns last 5 entries when 10-entry log written.
- `/api/superbrain/nodes` rejects directory-traversal in query params (test `domain=../etc`).

### Contract obligations

- NO writes to disk except for FastAPI's own access log (which goes to stderr).
- All file reads are wrapped in try/except — missing files return empty results, not 500.
- `tail_jsonl` reads the LAST N lines without loading the whole file into memory
  (use a chunked-tail or `deque(f, maxlen=N)` — must handle multi-GB logs).
- The Jinja template must escape user-supplied content (manifest paths, prompts) —
  do not render raw strings.
- No external deps beyond `fastapi`, `uvicorn`, `jinja2`. Add to `requirements.txt`.
- The dashboard module must be importable WITHOUT FastAPI installed (defer imports
  inside `app.py`'s factory); raise a clear ImportError only when `server.py` actually runs.

## 9. Proactive daemon contract (extras/proactive/ — owned by W4 agent)

The proactive daemon is a **Stop hook + reminder template**. v1 does NOT use OS schedulers
(Task Scheduler, launchd, cron) — that's v1.5. v1 fires reminders only when a Claude Code
session ends (Stop hook) and writes a check-in queue file the next session reads on
`SessionStart`/`UserPromptSubmit`.

### Files to produce

```
extras/proactive/
├── __init__.py
├── stop_hook.ps1                 # PowerShell Stop-hook entry; appends to check-in queue
├── stop_hook.sh                  # Unix equivalent
├── session_start_hook.ps1        # Reads check-in queue, injects pending reminders
├── session_start_hook.sh         # Unix equivalent
├── reminders.py                  # Pure-Python: queue read/write API
└── settings_additions.json       # The hook entries to merge into ~/.claude/settings.json
```

### Queue file format

Location: `~/.claude/loadout/checkin_queue.jsonl`

Each line is one reminder:

```json
{"id": "uuid", "scheduled_for": "2026-05-17T09:00:00Z", "kind": "daily_review", "message": "Time for your morning Superbrain review.", "fired": false}
```

### API (`reminders.py`)

```python
def queue_path() -> Path: ...
def enqueue(kind: str, message: str, scheduled_for: datetime) -> dict: ...
def pending(now: datetime) -> list[dict]: ...
    # Returns entries where scheduled_for <= now AND fired == false
def mark_fired(reminder_id: str) -> None: ...
```

### Contract obligations

- Atomic queue writes (temp + replace, like manifest).
- All times in UTC ISO 8601 with `Z`.
- The Stop hook MUST NOT block the user — it appends to the queue and exits within 200ms.
- The SessionStart hook is the surface that actually injects via
  `hookSpecificOutput.additionalContext` (matching the centcom auto-invoke pattern,
  not the deprecated `systemMessage` field).
- `settings_additions.json` must be valid for `settings_merge.merge()` (W1's API)
  to consume — same structure as `~/.claude/settings.json`'s `hooks` object.

### Hook path templating

`extras/proactive/settings_additions.json` (and any future extra's
`settings_additions.json`) uses the placeholder `{{LOADOUT_CLAUDE_HOME}}`
instead of hardcoded paths or shell variables like `%USERPROFILE%`.

**Why:** Claude Code's hook runner passes command strings directly to
PowerShell via `-File <path>`. PowerShell does **not** expand cmd.exe
environment variable syntax (`%VAR%`) in `-File` arguments, so hardcoded
`%USERPROFILE%` paths silently fail. Absolute paths are required; the
installer resolves them at install time.

**Convention:**

- Use `{{LOADOUT_CLAUDE_HOME}}` wherever `~/.claude` (the user's Claude
  home directory) appears in hook command strings.
- The installer calls `bundle_install.install_settings_additions(json_path,
  claude_home, manifest)` which internally calls
  `_resolve_settings_template(additions, claude_home)` to substitute the
  placeholder with the real absolute path before merging into
  `settings.json`.
- Both a Windows PowerShell entry and a Unix shell entry may appear under
  the same hook list; the install wizard filters by platform at install
  time (v1 ships both; filtering is a v1.5 enhancement).
- Backslashes in Windows paths are escaped to `\\` because they appear
  inside JSON string values.

`tests/test_reminders.py`:
- enqueue → pending(future) returns []
- enqueue → pending(after scheduled time) returns the entry
- mark_fired flips the flag; subsequent pending() omits it
- Concurrent writes don't corrupt the queue (use threading.Thread × 5).

## 10. Persona generator contract (extras/persona/ — owned by W4 agent)

Persona generator is a **non-interactive** template producer. It takes the wizard's
domain answers + a fresh 3-question dialog and emits a `CLAUDE.md` skeleton to
`~/.claude/loadout/persona/CLAUDE.md.template` (NOT directly to `~/.claude/CLAUDE.md`
— the user copies it themselves to preserve their existing prompt).

### Files to produce

```
extras/persona/
├── __init__.py
├── generator.py          # generate(answers: dict) -> str  (returns template body)
├── prompts.py            # The 3 follow-up questions and their type hints
└── templates/
    └── CLAUDE.md.j2      # Jinja template the generator fills
```

### API

```python
def generate(wizard_answers: dict, persona_answers: dict) -> str: ...
    # Returns rendered CLAUDE.md content. Does NOT write to disk.

def write_template(content: str, claude_home: Path) -> Path: ...
    # Writes content to claude_home / "loadout" / "persona" / "CLAUDE.md.template"
    # Atomic write. Returns the path. Does NOT touch the user's CLAUDE.md.

def run_dialog() -> dict: ...
    # Interactive prompt for 3 questions:
    # 1) "What name should Claude call you?" (default: $USER from env)
    # 2) "Pick a tone: terse / standard / verbose" (default: standard)
    # 3) "Any non-negotiable rules?" (free text, may be empty)
    # Returns dict with keys: name, tone, non_negotiables (list of stripped strings).
```

### Contract obligations

- Template emission is UTF-8 without BOM.
- The Jinja template MUST escape user inputs to prevent template injection
  (use Jinja's `autoescape=True` or explicit `|e`).
- generator.py has zero side effects beyond returning a string.
- No external deps beyond `jinja2` (already added for dashboard).

`tests/test_persona.py`:
- generator output contains user's name and tone.
- Non-negotiables list of N items produces N bullet lines in the template.
- Empty non-negotiables list omits the section entirely (no empty bullet list).
- write_template is atomic + returns the right path.

## 12. Lifecycle scripts (scripts/ — owned by W5 agent)

Three thin cross-platform script pairs (.ps1 + .sh) plus their Python implementations
under `installer/lifecycle/`. Scripts are thin shims that resolve the repo root and
call the Python entry points.

### Files to produce

```
scripts/
├── update.ps1            # invokes python -m installer.lifecycle.update
├── update.sh
├── uninstall.ps1         # invokes python -m installer.lifecycle.uninstall
├── uninstall.sh
├── doctor.ps1            # invokes python -m installer.lifecycle.doctor
└── doctor.sh

installer/lifecycle/
├── __init__.py
├── update.py             # main(): refresh git-installed plugins to latest ref
├── uninstall.py          # main(): restore settings backup; remove loadout dirs; KEEP manifest backup
└── doctor.py             # main(): structured health report
```

### update.py contract

```python
def main() -> int:
    # 1. Load manifest (refuse if missing — direct user to install first).
    # 2. For each component with kind=plugin and source starting "git+":
    #    - cd into install_path; `git fetch` + `git checkout <ref>` (or pull if ref==main).
    # 3. Update component.installed_at to now.
    # 4. Save manifest.
    # 5. Print summary: N plugins updated, M skipped, K errors.
    # 6. Return 0 on success, 1 on partial failure.
```

### uninstall.py contract

```python
def main(force: bool = False) -> int:
    # 1. Load manifest (no-op + exit 0 if missing).
    # 2. Confirm with user unless --force (read y/N from stdin; default N).
    # 3. Restore settings_backup → claude_home/settings.json (if backup exists).
    #    Keep the backup file on disk for safety (don't delete).
    # 4. Remove claude_home/loadout/ (manifest, checkin_queue, persona).
    # 5. For each component with kind=plugin: remove its install_path directory.
    #    DO NOT touch ~/.claude/plugins/ entries that aren't in the manifest.
    # 6. Print summary. Return 0.
```

**Safety obligations:**
- Never deletes anything outside `claude_home/loadout/` and the listed `install_path` dirs.
- Never deletes the settings backup file (user keeps recovery option).
- Refuses to operate if `claude_home` resolves to a path not under `Path.home()` (anti-symlink-escape).

### doctor.py contract

```python
def main() -> int:
    # Structured health report (stdout, machine-readable + human-readable):
    # 1. manifest present? schema valid? version field present?
    # 2. settings.json present? backup present?
    # 3. Each plugin's install_path exists?
    # 4. Each plugin's `.git` exists + `git status` clean?
    # 5. Each bundled skill/agent present in claude_home?
    # 6. Hooks registered in settings.json that point to loadout? scripts exist?
    # 7. Centcom log dirs exist (warn if absent, not error)?
    # 8. Python version >=3.11? `claude` CLI on PATH?
    # Returns 0 if all OK, 1 if any warnings, 2 if any errors.
```

Doctor output format:

```
[OK] Manifest: ~/.claude/loadout/manifest.json (v1.0.0)
[OK] Settings: ~/.claude/settings.json (backup present)
[OK] Plugin: superbrain (~/.claude/plugins/superbrain @ v1.0.0, clean)
[WARN] Centcom log directory missing: ~/.claude/skills/auto-invoke/log
[ERR] Plugin: centcom — install_path missing
Summary: 1 error, 1 warning, 12 ok. Exit 2.
```

### Smoke tests (tests/test_smoke.py — also owned by W5)

End-to-end orchestration tests that exercise the FULL install → use → uninstall cycle
against a tmp `claude_home`. Uses heavy mocking for git clone but exercises real
file operations otherwise.

Required scenarios:
1. **Fresh install:** stub wizard answers, mock subprocess git, call `installer.__main__.main()`,
   assert manifest exists, assert extras_enabled populated, assert settings.json contains hooks.
2. **Re-install rejected:** call main() twice; second call exits with code 2.
3. **Update path:** install → mock git pull → call `lifecycle.update.main()` → assert
   component `installed_at` advanced.
4. **Uninstall:** install → call `lifecycle.uninstall.main(force=True)` → assert manifest
   gone, settings.json restored from backup, loadout dirs gone, install_paths gone.
5. **Doctor health:** install → doctor → assert returns 0 with no errors.
6. **Doctor catches missing plugin:** install → delete one plugin dir → doctor returns 2.
7. **BANANA-test reproducible:** the cooperative-directive injection still composes
   under loadout-installed config — install fresh, simulate a UserPromptSubmit with
   the auto-invoke hook, capture the additionalContext, assert it matches the
   expected forced-skill format.

### Cross-platform script wrappers

`scripts/update.ps1` template:

```powershell
$ErrorActionPreference = "Stop"
$repoRoot = Split-Path $PSScriptRoot -Parent
python -m installer.lifecycle.update $args
exit $LASTEXITCODE
```

`scripts/update.sh` template:

```bash
#!/usr/bin/env bash
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
exec python3 -m installer.lifecycle.update "$@"
```

All three pairs follow the same shape; only the module name changes.

## 13. Documentation surface (docs/ + README.md — owned by W6 agent)

The user-facing documentation. v1 ships with everything needed to install, customize,
troubleshoot, and understand the v1.5/v2 roadmap. Marketing surface (60s demo) is
included.

### Files to produce

```
README.md                                # Repo root — the entry point
docs/
├── what-this-is.md                      # 1-page positioning: what Loadout is/isn't
├── 60-second-demo.md                    # Storyboard for the marketing video
├── adaptive-setup.md                    # How the wizard adapts to existing setups
├── customizing.md                       # How to edit bundles, add skills, write extras
├── roadmap.md                           # v1.5 (voice + polish), v2 (cross-AI + webhooks)
└── troubleshooting.md                   # Common errors + doctor command + recovery
```

### README.md required sections (top-of-file order)

1. **Title + tagline** — "Loadout: one-command Claude Code installer."
2. **60-second demo embed** — placeholder for GIF/MP4 link; storyboard is in `docs/60-second-demo.md`
3. **One-line install** — Windows + Unix copy-paste blocks
4. **What you get** — bullet list: Superbrain memory + Centcom forcing layer + curated skills + dashboard + proactive reminders + persona template
5. **Who this is for** — "Claude Code users + prosumers who want a complete personal-AI setup without assembling 30 components by hand." NOT mass-market.
6. **What this is NOT** — not a competing AI agent, not a new model, not a hosted SaaS.
7. **Prerequisites** — Python 3.11+, git, `claude` CLI.
8. **Customization** — link to docs/customizing.md, explain `patterns.yaml`/bundle YAMLs are user-editable.
9. **Update / uninstall** — link to scripts/.
10. **License** — MIT, Sanjith Satish 2026.
11. **Co-author note** — built with Claude.

### docs/60-second-demo.md storyboard structure

Scene-by-scene shot list with rough timing. Each scene has:
- Time range (e.g. `0:00–0:08`)
- Shot description
- On-screen text overlay (if any)
- Voiceover line (if any)

Scenes to cover:
1. **Hook (0–8s):** "Your Claude Code is missing a personality." Show stock CC opening blank.
2. **Install (8–25s):** Show `pip install loadout && loadout` flow. Wizard runs visibly.
3. **Memory demo (25–40s):** Type "remember that I prefer dark theme"; new session; ask "what theme do I like?" → correct answer.
4. **Proactive demo (40–50s):** End session; start new one; reminder fires automatically.
5. **Dashboard demo (50–58s):** Open `localhost:8770`; tabs visible.
6. **Close (58–60s):** "Loadout. Open-source. MIT. GitHub link."

### docs/troubleshooting.md required topics

- Wizard reports missing Python/git/claude
- Settings.json merge conflict
- Plugin git clone fails (network / auth / 404)
- Hook never fires (suspect Claude Code config — point to `doctor` command + this file)
- Dashboard port 8770 in use
- "How do I revert to before Loadout?" (manual settings-backup restore)
- "How do I debug the Centcom auto-invoke layer?" (point to `~/.claude/skills/auto-invoke/tools/audit.ps1`)

### docs/roadmap.md required content

For each of v1.5 and v2:
- Headline value proposition
- Concrete feature list with rough weekend estimates
- Why deferred from v1 (cite the original v1 lock decision)
- "Vote / file requests at" link to a GitHub Issues label

### Documentation obligations

- All code blocks in docs are TESTED (W5's smoke tests cover the install flow shown in README).
- No screenshots of broken/aspirational UI — only what actually ships in v1.
- Link integrity: every cross-link in docs must resolve to a file that exists at publish time.
- License headers in code files NOT in v1 — that's a separate W6.5 task (publish-prep).

### Tests (tests/test_docs.py)

- Every code block tagged `bash`/`powershell`/`python` in README + docs/*.md is parseable
  (best-effort — execute syntax check, not run).
- All relative links in markdown files resolve to existing files.
- README contains all 11 required sections (parse headings).
- docs/60-second-demo.md has at least 6 scene blocks with time ranges.

## 15. Voice wake (extras/voice/ — v1.5)

Generic whisper.cpp-based wake-word detector that listens via the microphone and
spawns `claude` CLI when the wake phrase fires. NOT Sentinel-specific — Sentinel
integration is a separate downstream that consumes the same activation contract.

### Constraints

- **Bootstrap rule:** $0 ongoing cost. Local-only inference. No cloud APIs.
- **Latency target:** wake-to-claude-prompt < 1.5s on a 5-year-old laptop (8GB RAM).
- **Cross-platform:** Windows + macOS + Linux. Same Python codebase, OS-specific
  audio backend chosen at runtime via `sounddevice` (PortAudio wrapper).
- **Privacy:** mic stream NEVER leaves the machine. No telemetry. No persistent
  audio retention.  Transcription uses a transient temp WAV file (approach B)
  because the whisper.cpp binary requires a file-path argument via ``-f``.
  The temp file is created with owner-only permissions (0o600 on Unix), its
  contents are zero-wiped before unlinking, and both the ``.wav`` and any
  ``.json`` sidecar are removed unconditionally in a ``finally`` block.
  Audio bytes exist in process memory only for the duration of the
  ``transcribe()`` call.

### Files to produce

```
extras/voice/
├── __init__.py
├── README.md                     # local docs: install whisper.cpp model, troubleshooting
├── wake_listener.py              # main loop: mic → whisper.cpp → wake match → spawn claude
├── audio_capture.py              # sounddevice wrapper with 16kHz mono PCM ring buffer
├── whisper_runner.py             # subprocess + IPC with whisper.cpp binary
├── wake_config.py                # WakeConfig dataclass (model path, wake phrase, threshold)
├── settings_additions.json       # OS service / autostart hook config
└── service/
    ├── voice.service.linux       # systemd user unit template
    ├── voice.plist.macos         # launchd template
    └── voice.xml.windows         # Task Scheduler XML template (logon trigger)

tests/test_voice.py               # mocked-audio tests
```

### Activation contract

When the wake phrase is detected with confidence >= threshold, the listener:

1. Plays a 200ms confirmation tone (optional, default OFF in v1.5).
2. Captures the next N seconds of audio (default 8s, configurable) for the prompt.
3. Transcribes the prompt audio via the same whisper.cpp instance.
4. Spawns `claude --print "<transcribed prompt>"` and pipes stdout to:
   - stdout of the listener process (for terminal users), AND
   - `~/.claude/loadout/voice/last_response.txt` (for downstream consumers like
     a text-to-speech daemon or Sentinel).
5. Resumes listening for the next wake phrase.

### whisper.cpp integration

Use the official whisper.cpp binary, NOT a Python rewrite. Why: native C++ is
~2-3× faster than pywhispercpp on CPU; binary distribution is trivial.

`whisper_runner.py` responsibilities:
- Locate whisper.cpp binary (env var `WHISPER_BIN` or `~/.local/bin/whisper` or PATH).
- Locate the model file (default `~/.claude/loadout/voice/models/ggml-tiny.en.bin`,
  ~75MB; user can swap to base/small via `wake_config.yaml`).
- On first run, prompt the user to download the model (provide curl URL); do NOT
  bundle the model in the repo.
- Run whisper as a subprocess in streaming mode with stdin = raw PCM, stdout = JSON
  transcripts. Parse incrementally.

### Wake-phrase matching

Configurable phrase, default `"hey claude"`. Matching is:

1. Whisper transcript normalized (lowercase, strip punctuation).
2. Fuzzy-match against wake phrase using `difflib.SequenceMatcher.ratio()`.
3. Trigger if ratio >= `WakeConfig.threshold` (default 0.75).

This tolerates "hey clawd", "hey claude please", but rejects "I just claud-ed my way home".

### `wake_config.yaml` schema (lives at `~/.claude/loadout/voice/wake_config.yaml`)

```yaml
wake_phrase: "hey claude"
threshold: 0.75
model: "ggml-tiny.en.bin"
prompt_capture_seconds: 8
confirm_tone: false
language: "en"
mic_device: null                  # null = system default; or a specific name
last_response_path: "~/.claude/loadout/voice/last_response.txt"
```

### Tests (tests/test_voice.py)

- `wake_listener.match_wake_phrase("hey claude", "hey claude")` → True
- `... ("hey clawd what time is it", "hey claude")` → True (ratio >= 0.75)
- `... ("hello there", "hey claude")` → False
- `audio_capture.ring_buffer_returns_last_n_seconds` (using a synthetic PCM stream)
- `whisper_runner.parse_transcript_json` (parse known-good whisper.cpp output)
- `wake_listener.full_flow` (mocked audio + mocked whisper.cpp subprocess → asserts
  `claude` subprocess invoked with the transcribed prompt)
- `wake_config.load_with_defaults_when_file_missing`

NO test should actually invoke whisper.cpp, mic capture, or the real `claude` CLI.
All three are mocked.

### Service installer

Each platform's service template, when registered, runs `python -m extras.voice.wake_listener`
at user logon (Windows Task Scheduler logon trigger; macOS launchd RunAtLoad;
Linux systemd `--user` service).

Registration is wired through the wizard's `voice` extra (NEW in v1.5 — add it to
the wizard's question 5 options) and `bundle_install.install_settings_additions()`.

### Out of scope for v1.5

- Continuous wake-word retraining
- Sentinel-specific authentication (separate plugin)
- Multi-language wake phrase (English only in v1.5)
- TTS response readback (Sanjith may add via a v1.5.1 patch; not blocking v2)

## 16. OS scheduling (extras/scheduling/ — v1.5)

Replaces the v1 Stop-hook-only proactive reminders with real OS-level scheduling
so reminders fire even when Claude Code is not running.

### Files to produce

```
extras/scheduling/
├── __init__.py
├── scheduler.py                  # register/unregister/list scheduled reminders
├── platform_windows.py           # schtasks subprocess wrapper
├── platform_macos.py             # launchctl + plist generation
├── platform_linux.py             # systemd --user timer generation
└── settings_additions.json       # NEW: registers a `schedule` CLI subcommand

scripts/schedule.ps1
scripts/schedule.sh                # `loadout schedule add "daily morning review" --cron "0 9 * * *"`

tests/test_scheduling.py
```

### scheduler.py API

```python
def add(name: str, cron: str, message: str) -> str: ...
    # Returns scheduled task id. Cron is standard 5-field expression.
    # Internally: pick platform module → generate config → register with OS.

def remove(task_id: str) -> None: ...
def list_scheduled() -> list[dict]: ...
    # Returns [{id, name, cron, message, next_fire, platform}, ...]
def fire_handler() -> None: ...
    # Entry point invoked by the OS scheduler. Reads which task fired, enqueues
    # a reminder into the v1 checkin_queue.jsonl (so the existing SessionStart
    # hook handles delivery — no duplicate plumbing).
```

### Platform-specific generators

- **Windows:** `schtasks /Create /TN "loadout-<id>" /TR "python -m extras.scheduling.scheduler --fire <id>" /SC DAILY /ST 09:00`
- **macOS:** generate `~/Library/LaunchAgents/loadout-<id>.plist` with `StartCalendarInterval` and `launchctl load` it.
- **Linux:** generate `~/.config/systemd/user/loadout-<id>.timer` + matching `.service`, `systemctl --user enable --now`.

### Coordination with v1 proactive

The OS scheduler's only job is to drop reminders into the existing
`~/.claude/loadout/checkin_queue.jsonl`. The v1 SessionStart hook continues to
deliver them on the NEXT Claude Code session start. This decouples
"scheduled-to-fire" from "delivered-to-user" — perfect for users who don't have
Claude Code open at 9am exactly.

### Tests

- `scheduler.add` calls the right platform module's register function
- Platform modules are tested with subprocess mocks (no real schtasks/launchctl/systemctl)
- Cron expression validation: reject invalid 4-field or 6-field strings
- Integration: `fire_handler` correctly enqueues into the v1 queue

## 17. Dashboard polish (extras/dashboard/ — v1.5)

Mixed-media support + UX upgrades on the existing v1 dashboard. NOT a rewrite —
strictly additive routes + UI components.

### New endpoints

| Method | Path | Returns |
|---|---|---|
| GET | `/api/scheduled` | List of OS-scheduled tasks from `scheduling.list_scheduled()` |
| GET | `/api/voice/last_response` | Contents of `~/.claude/loadout/voice/last_response.txt` (or empty) |
| GET | `/api/voice/status` | `{listening: bool, model_present: bool, last_wake: timestamp}` |
| POST | `/api/reminders` | Enqueue a one-off reminder (single endpoint that POSTs to v1 queue) |

Note `POST /api/reminders` breaks the v1 read-only invariant. **Document this
breaking change in v1.5 release notes.** Add CSRF token validation: the dashboard
emits a CSRF token on `/` page load, every POST must include it.

### New UI tabs

- **Scheduled** tab: list scheduled reminders + add-new form
- **Voice** tab: status indicator + last transcript + (future) push-to-talk button

### Tests

- `/api/scheduled` returns mocked scheduler list
- `/api/voice/last_response` returns content or empty, never 500
- `POST /api/reminders` without CSRF → 403
- `POST /api/reminders` with CSRF → enqueues + 200

## 19. Cross-AI memory adapters (extras/crossai/ — v2)

Bridges Superbrain (the user's local knowledge graph) into other AI assistants so
the user's memory follows them across ChatGPT, Gemini, Codex, and Grok. This is
the largest v2 anchor — the moat that makes Loadout valuable across the AI ecosystem.

### Constraints

- **Local-only inference of WHAT to share.** A local Python module filters which
  Superbrain nodes are sent to which external service. No cloud-side relevancy
  inference (would leak everything by default).
- **No managed service.** Every adapter is a local Python module the user installs.
  We never proxy traffic through Sanjith's infrastructure (bootstrap rule + no
  hosted tier).
- **OAuth where supported; API keys where not.** ChatGPT (custom GPT actions),
  Gemini (extensions API), Codex (no native memory yet — exports as system prompt
  injection), Grok (X API + memory hints in conversation prefix).
- **User-controlled granularity.** Each adapter has a `share_policy` config:
  domains to share, types to share, max-recency window, exclude-by-tag list.
- **No silent telemetry.** All sync events logged to `~/.claude/loadout/crossai/sync_log.jsonl`.

### Files to produce

```
extras/crossai/
├── __init__.py
├── README.md                       # user setup guide per platform
├── core.py                         # SharePolicy dataclass, node-filter logic, sync_log
├── adapters/
│   ├── __init__.py
│   ├── base.py                     # Adapter ABC: authenticate(), push(nodes), pull(), test_connection()
│   ├── chatgpt.py                  # Custom GPT actions integration
│   ├── gemini.py                   # Gemini Extensions / API
│   ├── codex.py                    # OpenAI Codex (system-prompt injection fallback)
│   └── grok.py                     # xAI / X API (conversation-prefix hints)
├── cli.py                          # `loadout crossai sync --target chatgpt`
├── share_policy.yaml.template      # user-editable policy file
└── settings_additions.json         # registers crossai CLI subcommand + optional sync hook

scripts/crossai.{ps1,sh}            # thin wrappers around cli.py

tests/test_crossai.py
```

### `core.py` — SharePolicy + node filter

```python
@dataclass
class SharePolicy:
    target: str                              # "chatgpt" | "gemini" | "codex" | "grok"
    domains: list[str] = field(default_factory=list)    # ["cs", "personal-ai"] — empty = all
    types: list[str] = field(default_factory=list)      # ["concept", "decision"] — empty = all
    max_recency_days: int = 90               # only nodes touched within N days
    exclude_tags: list[str] = field(default_factory=list)  # tags that veto a node
    max_nodes_per_sync: int = 50             # hard cap per push

def filter_nodes(policy: SharePolicy, all_nodes: list[dict]) -> list[dict]:
    """Pure function — applies policy to a node listing from extras.dashboard.readers.list_superbrain.
    Returns a list of summaries (NOT bodies) sized to max_nodes_per_sync."""

def log_sync(target: str, count: int, success: bool, message: str = "") -> None:
    """Append a sync event to ~/.claude/loadout/crossai/sync_log.jsonl. Atomic write."""
```

### `adapters/base.py`

```python
class Adapter(ABC):
    @abstractmethod
    def authenticate(self) -> bool:
        """Verify credentials are configured + valid. Returns False on missing keys.
        NEVER prompts interactively — that's the cli.py's job."""

    @abstractmethod
    def push(self, nodes: list[dict]) -> dict:
        """Send N node summaries to the external service. Returns {accepted: int, rejected: int, message: str}."""

    @abstractmethod
    def test_connection(self) -> dict:
        """Lightweight ping. Returns {ok: bool, message: str}."""

    @classmethod
    @abstractmethod
    def credentials_help(cls) -> str:
        """Return human-readable setup instructions for this adapter's credentials."""
```

### Per-adapter specifics

**chatgpt.py:**
- Uses OpenAI's Custom GPT actions framework. The user creates a private GPT with
  a single action that POSTs to a local HTTPS endpoint Loadout exposes (NOT
  implemented in v2 — defer to v2.1 if needed). For v2, the adapter formats
  Superbrain nodes as a single-file JSON blob the user manually uploads to their
  Custom GPT's "Knowledge" panel. `push()` writes to `~/.claude/loadout/crossai/exports/chatgpt-<ts>.json`.
- Credentials: none for v2 (manual upload).

**gemini.py:**
- Uses Google's Gemini API with the `system_instruction` field. Adapter generates
  a memory-augmented system instruction string and writes it to
  `~/.claude/loadout/crossai/exports/gemini-system-instruction-<ts>.txt`. User
  pastes into their Gemini chat or API client.
- Credentials: optional `GEMINI_API_KEY` for direct API testing (test_connection only).

**codex.py:**
- Codex (OpenAI's coding agent) accepts a "context" prefix. Same export pattern:
  write a context blob to `~/.claude/loadout/crossai/exports/codex-context-<ts>.md`.
- Credentials: none.

**grok.py:**
- xAI's Grok has "Memories" UI but no programmatic write API as of late 2026.
  Adapter formats nodes as a "Remember these about me:" preface the user can paste
  into a Grok conversation to seed Memories.
- Credentials: optional `XAI_API_KEY` for future API integration; not used in v2.

### CLI surface

```
loadout crossai sync --target chatgpt [--dry-run]
loadout crossai list-targets
loadout crossai test --target gemini
loadout crossai show-policy --target chatgpt
loadout crossai edit-policy --target chatgpt   # opens share_policy.yaml in $EDITOR
```

### Tests (tests/test_crossai.py)

Required:
1. `SharePolicy` default values + validation (negative max_recency_days raises)
2. `filter_nodes` with empty domains → all domains pass
3. `filter_nodes` with specific domains → only those pass
4. `filter_nodes` with `max_recency_days=7` → excludes older nodes (use stub `updated` field)
5. `filter_nodes` with `exclude_tags` → vetoes matching nodes
6. `filter_nodes` respects `max_nodes_per_sync`
7. `log_sync` appends atomic JSONL entries
8. Each adapter: `test_connection()` returns dict shape; `push()` writes export file with correct name pattern
9. Each adapter: `authenticate()` returns False when env var missing, True when set
10. CLI: `sync --target X --dry-run` exercises the flow without writing exports

NO test should make real HTTP calls. Use `unittest.mock.patch` on any `requests.post` / `urllib.request.urlopen`. Use `tmp_path` for export dirs.

### Contract obligations

- All exports are JSON or markdown text — no binary blobs.
- Adapter classes are stateless (no instance state beyond config).
- `sync_log.jsonl` writes are atomic.
- NO node bodies are exported by default — only frontmatter summaries. (Users can opt-in to body export via policy flag in a future version; v2 = summaries only.)

## 20. Webhook bridges (extras/webhooks/ — v2)

Bridges Loadout into messaging platforms so Claude can text the user (Telegram /
Discord / SMS via Twilio). v2's second anchor: proactive surface beyond Claude Code.

### Constraints

- **No managed service.** Each bridge is a local Python process the user runs.
  Bot tokens / API keys live in the user's environment.
- **Bidirectional optional.** v2 ships outbound-only (Loadout → platform). Inbound
  (user replies → Claude) is v2.1.
- **Trust boundary.** Outbound messages come from the v1 `reminders.queue` or the
  new `webhooks.queue`. Both are subject to the same prompt-injection sanitization
  pipeline as v1.5's dashboard POST endpoint.

### Files to produce

```
extras/webhooks/
├── __init__.py
├── README.md                       # per-platform setup (bot tokens, channel IDs)
├── core.py                         # WebhookMessage dataclass + queue API + sanitization
├── adapters/
│   ├── __init__.py
│   ├── base.py                     # Bridge ABC: send(message), test()
│   ├── telegram.py                 # python-telegram-bot (or direct HTTP) — outbound only
│   ├── discord.py                  # discord.py webhook URL — outbound only
│   └── sms.py                      # Twilio API — outbound only
├── cli.py                          # `loadout webhooks send --to telegram --message "..."`
├── daemon.py                       # optional polling daemon that flushes webhooks.queue
└── settings_additions.json         # registers webhooks CLI + optional autostart service

tests/test_webhooks.py
```

### `core.py`

```python
@dataclass
class WebhookMessage:
    target: str                  # "telegram" | "discord" | "sms"
    text: str
    created_at: str              # ISO 8601 Z
    sent: bool = False
    error: str | None = None

WEBHOOKS_QUEUE = "~/.claude/loadout/webhooks/queue.jsonl"

def enqueue(target: str, text: str) -> dict:
    """Sanitize via _sanitize_for_webhook(text). Reject if injection-bearing.
    Append to queue atomically. Returns the persisted message dict."""

def pending() -> list[dict]:
    """Return all queue entries where sent == false."""

def mark_sent(message_id: str, error: str | None = None) -> None: ...

def _sanitize_for_webhook(text: str) -> str:
    """Reuse the same regex-rejection logic as extras.dashboard.app._sanitize_dashboard_message.
    Raises ValueError if text contains prompt-injection patterns."""
```

### `daemon.py`

Background process that polls `webhooks.queue.jsonl` every N seconds and dispatches
pending messages to their respective adapters. Logs outcomes. Runs via the same
OS-service template pattern as voice wake.

```python
def main() -> None:
    """Poll loop: read pending(), for each entry call adapters[target].send(),
    mark_sent() with error capture. Default interval: 30s. Configurable via
    ~/.claude/loadout/webhooks/daemon_config.yaml."""
```

### Per-adapter specifics

**telegram.py:**
- Bot token from `TELEGRAM_BOT_TOKEN` env var.
- Target chat_id from `TELEGRAM_CHAT_ID` env var.
- HTTP POST to `https://api.telegram.org/bot<TOKEN>/sendMessage`.
- Standard library only (no python-telegram-bot dep) — use `urllib.request`.

**discord.py:**
- Webhook URL from `DISCORD_WEBHOOK_URL` env var (creator-only secret).
- HTTP POST with `{content: text}`.
- Standard library only.

**sms.py:**
- Twilio creds from `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM`, `TWILIO_TO`.
- HTTP POST to Twilio's REST API.
- Standard library only.

NO `requests`, NO `httpx`, NO platform SDKs — keep deps small. All three adapters
use `urllib.request` for HTTP. Each adapter handles its own JSON encoding +
Basic-auth header building.

### CLI surface

```
loadout webhooks send --to telegram --message "test"   # one-shot send (bypasses queue)
loadout webhooks enqueue --to discord --message "..."  # queue it; daemon sends
loadout webhooks list                                  # show pending
loadout webhooks daemon                                # foreground daemon
loadout webhooks test --to sms                         # ping w/o sending
```

### Tests (tests/test_webhooks.py)

Required:
1. `enqueue` sanitizes — rejects injection-bearing text with ValueError
2. `enqueue` writes atomic JSONL
3. `pending` returns sent=false entries; `mark_sent` flips the flag
4. Each adapter's `send()` calls `urllib.request.urlopen` with correct URL + JSON body (mock urlopen)
5. Each adapter's `test()` does a lightweight ping with mock urlopen
6. `daemon.main` (run for one iteration via patched sleep) dispatches pending and marks sent
7. Cross-platform message size limits: Telegram 4096 char, Discord 2000 char, SMS 1600 char — assert truncation if oversize

NO test makes real HTTP calls. ALL `urllib.request.urlopen` mocked.

### Contract obligations

- No new HTTP libraries — stdlib only.
- All credentials via env vars; never hardcoded; never logged.
- All webhook messages routed through `_sanitize_for_webhook` (defense in depth).
- Queue writes atomic.
- Daemon process is restart-safe (sent flag persists across restarts).

### Out of scope for v2

- Inbound webhooks (user replies → Claude) — v2.1
- Per-platform rich media (images, audio, files) — v2.1
- Multi-recipient routing — v2.1
- Encrypted credentials storage — v2.1 (env vars in v2)

## 21. Coordination points (do NOT diverge)

| Concern | Who decides | Where pinned |
|---|---|---|
| Manifest schema | This contract §2 | §2 above |
| Manifest file path | This contract §1 | §1 above |
| Settings merge behavior | This contract §4 | §4 above |
| Bundle file naming | This contract §5 | §5 above |
| Component kinds | This contract §2 | `ComponentKind` literal |
| Timestamp format | This contract §2 | ISO 8601 with `Z` |
| Python version target | 3.11+ (matches Superbrain) | here |
| YAML library | `pyyaml` (stdlib-adjacent, ubiquitous) | here |
| JSON write style | `indent=2`, no trailing newline | here |

If an agent needs to deviate from this contract, STOP and surface the conflict.
Do not silently fork.
