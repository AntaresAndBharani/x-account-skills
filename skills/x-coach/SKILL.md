---
name: x-coach
description: >-
  Structured end-to-end X (Twitter) growth sprint coach taking an account from
  zero to 10,000 followers across 26 two-week sprints and four compounding
  phases (Reset/Cleanup, Reply Engine, Authority Threads, Breakout Scale).
  Tracks daily 30-45 minute checklists, streaks, follower pace vs S-curve
  targets, phase gates, sprint retros, and built-in niche presets (starting
  with `quant-ai-cs-math`). Use when the user asks to start or review a growth
  sprint, check their 0-to-10K roadmap or pace, run a sprint retro, check off
  daily growth tasks, or initialize a niche preset. Don't use for single-week
  content calendars (use /x-plan), follow-list cleanup (use /x-clean), drafting
  posts (use /x-post), or software engineering sprint planning.
---

# x-coach

The structured E2E growth coach. `/x-plan` picks this week's posts; `/x-coach`
runs the full 12-month arc from reset to 10,000 followers across 26 two-week
sprints with explicit phase gates, daily 30–45 minute habits, and bi-weekly
retrospectives.

Run the bundled script directly from this skill directory as a black box:

```bash
python3 scripts/sprint.py init --preset quant-ai-cs-math --json
python3 scripts/sprint.py status --json
python3 scripts/sprint.py today --json
python3 scripts/sprint.py check daily_post --done --json
python3 scripts/sprint.py log-followers 240 --following 310 --json
python3 scripts/sprint.py gate p0_profile_85 --done --json
python3 scripts/sprint.py advance --json
python3 scripts/sprint.py roadmap --json
```

Reference files:

- `references/roadmap.json` — 4-phase compounding S-curve, phase gates, and
  daily checklist templates.
- `references/presets/quant-ai-cs-math.json` — built-in starter preset
  ("AI, CS & Math applied to trading and markets", English, X Premium).

## State directory

Resolve `$X_STATE` as `./.x-account/` if that directory exists in the active
workspace, otherwise `~/.gemini/config/x/`.

This skill shares `$X_STATE/coach.db` (SQLite) with `/x-clean` and the
companion local PWA (`python3 app/server.py`), and keeps `$X_STATE/sprint.md`
in sync so every other `/x-*` skill sees the active phase and sprint.

## The 4 compounding phases (26 sprints)

| phase | sprints | focus | milestone |
| --- | --- | --- | --- |
| **0. Reset & Cleanup** | Sprint 1 | Lock `voice.md`, profile >= 85/100, pinned post, start `/x-clean`, seed 15+ `VIP_ENGAGE` | Ready to grow |
| **1. Reply Engine** | Sprints 2–10 | Daily reply block, sharp single posts, weekly code/chart/math visual, peer DMs | 1,000 followers |
| **2. Authority Threads** | Sprints 11–18 | Weekly Premium long-post/thread, flagship repos/notebooks, `/x-repurpose`, bi-weekly `/x-audit` | 5,000 followers |
| **3. Breakout Scale** | Sprints 19–26 | `/x-viral` outlier replication, breaking quote-takes, recurring franchises, quarterly `/x-clean` | 10,000 followers |

## Workflow

1. **Check status first.** Run `python3 scripts/sprint.py status --json` and
   read `$X_STATE/voice.md`, `$X_STATE/cleaner.md`, and `$X_STATE/plan.md`.
2. **Respect phase gates.** Do not skip ahead to viral scaling while Phase 0
   positioning or follow hygiene is incomplete unless the user explicitly asks
   to override (`--force`).
3. **Coach the daily 30–45 minute block.** Give concrete, low-friction next
   actions tied to the active sprint and delegate copy drafting to `/x-post`,
   `/x-thread`, `/x-comment`, `/x-reply`, and `/x-human`.
4. **Run sprint retros honestly.** Use real logged metrics, follower snapshots,
   and `/x-audit` CSV findings. Never fabricate growth numbers or proof —
   leave `{{your number}}` whenever data is missing.
5. **Human-in-the-loop.** Never schedule, post, reply, follow, or unfollow on
   X automatically.

## Output format

```
COACH  ·  Sprint 1 (Phase 0: Reset & Cleanup)  ·  Streak: 3d
PACE:  142 / 10,000 (1.4%)  ·  Target this sprint: 200  ·  ON_TRACK

TODAY (40m)
  [x] Manual follow-cleaner batch (10m)
  [ ] 10 high-signal replies on VIP_ENGAGE accounts (15m)
  [ ] Draft, humanize, and publish 1 sharp post (15m)

NEXT LEVER: ...
```
