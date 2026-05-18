# 60-Second Demo Storyboard

Intended for screen capture. Record at 1920×1080, terminal font size 18pt (JetBrains Mono or equivalent). Pre-open browser tab to `localhost:8770` before recording.

---

## Scene 1 — Hook (0:00–0:08)

**Shot:** Split screen. Left: Claude Code terminal, blank prompt. Right: checklist of 30 components (Superbrain, Centcom, critical-thinking, web-safety, auto-invoke, ...) with none checked.

**On-screen text:** "Your Claude Code has no memory, no routing, no personality."

**Voiceover:** "Out of the box, Claude Code remembers nothing between sessions and routes nothing automatically. Getting a real setup takes 30 components and a day of configuration."

---

## Scene 2 — Install (0:08–0:25)

**Shot:** Terminal. Run the three-command install sequence. Wizard appears and scrolls through all six questions. Answers are pre-filled for speed: developer role, "ml, design" domains, all extras on, standard budget.

**On-screen text:** None — let the terminal speak.

**Voiceover:** "Loadout. Clone, pip install, run the wizard. Six questions. The rest is automatic."

**Note:** Pre-run `git clone` before recording to avoid network delay on camera. Start the recording from `pip install -r requirements.txt`.

---

## Scene 3 — Memory demo (0:25–0:40)

**Shot:** Two-pane terminal. Left pane: session A — type "remember that I prefer dark theme for all generated UIs". Right pane: new session B (Ctrl+C, reopen claude) — type "what theme do I prefer?" and Claude responds with the correct answer retrieved from Superbrain.

**On-screen text:** "Cross-session memory. No repetition."

**Voiceover:** "Tell Claude something once. Next session, it already knows."

**Note:** Requires Superbrain actually installed. Run the demo against your real `~/.claude` — not a temp env.

---

## Scene 4 — Proactive demo (0:40–0:50)

**Shot:** End a Claude session (Ctrl+C). The Stop hook fires visibly — a single line printed: "Reminder queued: morning review at 09:00". Open a new session immediately. SessionStart hook fires: "You have 1 pending check-in: morning review."

**On-screen text:** "Proactive. Fires when you open Claude, not on a fixed clock."

**Voiceover:** "Loadout's proactive daemon queues reminders when you close a session and surfaces them when you open the next one."

---

## Scene 5 — Dashboard demo (0:50–0:58)

**Shot:** Browser cut to `localhost:8770`. Tab through the four views: Manifest (shows installed components), Classifications (last 10 prompt classes), Invocations (which skills fired), Superbrain nodes (domain list).

**On-screen text:** "Dashboard. Localhost. Read-only. No accounts."

**Voiceover:** "The dashboard shows what's installed, what's firing, and what's in your memory graph — all local, all read-only."

---

## Scene 6 — Close (0:58–1:00)

**Shot:** Static card. White text on dark background.

**On-screen text:**
```
Loadout
Open-source. MIT.
github.com/sanjithsatish-max/loadout
```

**Voiceover:** "Loadout. Open-source, MIT licensed."

---

## Shot list / pre-recording checklist

- [ ] Terminal: JetBrains Mono or Fira Code, 18pt, dark theme
- [ ] Terminal window: 120 columns, no distracting PS prompt (strip to bare `$`)
- [ ] Browser: `localhost:8770` pre-loaded; DevTools closed; no other tabs visible
- [ ] Shell history: clear it so arrow-up doesn't show irrelevant commands
- [ ] Network: run `git clone` and `pip install` before camera on; Scene 2 starts from wizard only
- [ ] Superbrain: must have at least one memory node so the retrieval demo is non-empty
- [ ] Proactive: queue one reminder manually before Scene 4 so the hook fires on cue
- [ ] Recording software: OBS or QuickTime; record at 1920×1080, 30fps minimum
- [ ] Audio: use a pop filter; no background music on the first cut
