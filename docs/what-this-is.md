# What Loadout Is

## The problem

Claude Code ships with no default configuration. Getting it to the point where it remembers your decisions, routes prompt classes to the right skills, fires proactive check-ins, and maintains a consistent persona requires:

- Cloning and wiring Superbrain (persistent memory vault)
- Cloning and wiring Centcom (skill-forcing layer)
- Selecting and installing role-specific skills
- Merging hooks into `~/.claude/settings.json` without destroying what's already there
- Optionally: dashboard, proactive daemon, persona template

Doing this by hand takes the better part of a day for someone who knows the ecosystem. For someone new to it, it's a multi-day research project.

## The shape

One repo, one wizard, one command.

```
python -m installer
```

The wizard asks six questions (role, domains, extras, council budget). Then:

1. Backs up your existing `~/.claude/settings.json`
2. Merges hooks additively — existing config preserved
3. Detects already-installed plugins and skips re-clone
4. Installs Superbrain + Centcom + core skills + your role bundle
5. Optionally installs dashboard, proactive daemon, persona template
6. Writes `~/.claude/loadout/manifest.json` — the recovery record

Total: under 15 minutes on a normal connection. The manifest tracks every component so `update`, `uninstall`, and `doctor` all have a ground truth to work from.

## Why now

MCP went mainstream in early 2026. Plugin ecosystems exploded. The number of Claude Code components worth running has crossed a threshold where manual assembly is the bottleneck, not the components themselves.

Loadout is an assembly play. The underlying pieces (Superbrain, Centcom, auto-invoke, graphify) are the value; Loadout's job is to wire them together correctly the first time and keep them running across updates.

The timing matters: before the ecosystem matured, there wasn't enough worth assembling. Now there is.
