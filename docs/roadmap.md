# Roadmap

v1 is locked. The features below were deferred from v1 due to build-time constraints — each was evaluated and explicitly cut, not forgotten.

File requests and votes at: [github.com/sanjithsatish-max/loadout/issues?q=label%3Av1.5-wishlist](https://github.com/sanjithsatish-max/loadout/issues?q=label%3Av1.5-wishlist)

---

## v1.5

### Voice wake (whisper.cpp)

**Value:** Say a wake phrase to start a Claude Code session hands-free, transcribed locally via whisper.cpp.

**Features:**
- Generic whisper.cpp integration (not hardware-specific)
- Cross-OS audio capture (PortAudio)
- Configurable wake phrase
- Transcription piped to `claude` CLI stdin

**Estimate:** 3–4 weekends.

**Why deferred from v1:** Cross-OS audio is a 3-weekend project on its own. whisper.cpp build dependencies (cmake, BLAS) add platform-specific complexity that would have blocked v1 shipping. v1's Stop hook + proactive reminders give 80% of the "always-on" value without the audio stack.

**Vote:** [label:v1.5-wishlist + voice](https://github.com/sanjithsatish-max/loadout/issues?q=label%3Av1.5-wishlist+label%3Avoice)

---

### OS-scheduled proactive (Task Scheduler / launchd)

**Value:** Fire reminders on a real clock schedule, not only when a Claude session ends.

**Features:**
- Windows: Task Scheduler XML template, created at install time
- macOS: launchd plist template
- Linux: cron entry (optional, user-approved)
- Shared queue format with v1 proactive (same `checkin_queue.jsonl`)

**Estimate:** 1.5 weekends.

**Why deferred from v1:** v1's Stop-hook-based proactive covers the 80% case (you open Claude, you see reminders). OS scheduler integration requires privilege escalation dialogs, platform-specific XML/plist generation, and teardown during uninstall — all of which add surface area that doesn't belong in a first release.

**Vote:** [label:v1.5-wishlist + scheduler](https://github.com/sanjithsatish-max/loadout/issues?q=label%3Av1.5-wishlist+label%3Ascheduler)

---

### Mixed-media dashboard polish

**Value:** Dashboard tabs that render images, embedded videos, and pinned markdown nodes alongside the existing manifest/classifications/invocations views.

**Features:**
- Image thumbnail rendering from Superbrain vault
- Embedded video links (not hosting — links to local files)
- Pinnable nodes from the Superbrain graph
- Better dark-theme typography

**Estimate:** 2 weekends.

**Why deferred from v1:** v1's dashboard is utilitarian: four tabs, text-only, dark theme. The additional media rendering requires a Jinja template rewrite and additional static asset pipeline. v1 ships the read-only data views first; polish in v1.5 once there's user feedback on which tabs matter.

**Vote:** [label:v1.5-wishlist + dashboard](https://github.com/sanjithsatish-max/loadout/issues?q=label%3Av1.5-wishlist+label%3Adashboard)

---

### Stock auto-update widgets

**Value:** Dashboard widget that pulls a live stock/crypto/data feed and displays it in the Claude Code dashboard.

**Features:**
- Widget API contract (plug-in interface, not hardcoded symbols)
- Per-user API key configuration (not bundled keys)
- Refresh interval configuration

**Estimate:** 1 weekend (widget API only; widgets themselves are user-authored).

**Why deferred from v1:** Per-user API keys make this inherently personalized. v1 ships the widget API contract; users add their own widgets against it. Bundling opinionated widgets (stock tickers, weather) into the repo would add maintenance surface for data that changes constantly.

**Vote:** [label:v1.5-wishlist + widgets](https://github.com/sanjithsatish-max/loadout/issues?q=label%3Av1.5-wishlist+label%3Awidgets)

---

## v2

### Cross-AI memory adapters

**Value:** Superbrain vault readable by ChatGPT, Gemini, Codex, Grok — same persistent memory, multiple AI frontends.

**Features:**
- HTTPS API server exposing Superbrain retrieval
- OAuth per provider
- Adapter per provider (GPT plugin format, Gemini function calling, etc.)
- Sync conflict resolution

**Estimate:** 6–8 weekends.

**Why deferred:** This is a separate product. It requires a persistent HTTPS server, OAuth flows for multiple providers, and ongoing maintenance of per-provider adapter contracts. It cannot ship until v1 has enough users to validate that cross-AI memory is the actual bottleneck. The v1 lock decision explicitly called this out as a "whole separate product" risk.

**Vote:** [label:v2-wishlist + cross-ai](https://github.com/sanjithsatish-max/loadout/issues?q=label%3Av2-wishlist+label%3Across-ai)

---

### Webhook bridges (Telegram / Discord / SMS)

**Value:** Proactive reminders and Claude session summaries delivered to Telegram, Discord, or SMS.

**Features:**
- Per-platform bot setup (Telegram Bot API, Discord Webhooks, Twilio)
- Shared outbox queue format
- Opt-in per channel

**Estimate:** 3–4 weekends.

**Why deferred:** Per-platform bots require credentials, hosting, and ongoing API maintenance. v1's proactive daemon already surfaces reminders inside Claude Code sessions — the webhook bridges add reach outside the terminal, which is a v2 problem once v1 has proven the reminder model works.

**Vote:** [label:v2-wishlist + webhooks](https://github.com/sanjithsatish-max/loadout/issues?q=label%3Av2-wishlist+label%3Awebhooks)

---

### Cloud-hosted tier

**Value:** Managed Loadout instances — no local Python, no git, just a browser.

**Why deferred:** Hosting + auth + ongoing ops costs are an open question. v1 is intentionally local-only. A cloud tier will only make sense after v1 has enough adoption to know whether there's a segment that needs it and can pay for it. Not scoped, not designed, deferred indefinitely.

**Vote:** [label:v2-wishlist + cloud](https://github.com/sanjithsatish-max/loadout/issues?q=label%3Av2-wishlist+label%3Acloud)
