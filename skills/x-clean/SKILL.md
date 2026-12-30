---
name: x-clean
description: >-
  Audit, classify, and safely clean up who the user follows on X (Twitter)
  using ToS-safe Archive imports (`following.js`) and pasted Following page
  batches. Scores accounts into `VIP_ENGAGE`, `KEEP`, `MUTE`, or `UNFOLLOW`,
  protects whitelisted accounts, outputs safe daily manual unfollow batches
  (default 30/day), and promotes `VIP_ENGAGE` handles into `/x-plan`. Use when
  the user wants to clean up their following list, trim noisy/off-niche
  follows, triage who to unfollow or mute, or seed VIP engagement accounts.
  Don't use for scraping X timelines, automated unfollowing, auditing post
  analytics CSVs (use /x-audit), or building weekly content plans (use /x-plan).
---

# x-clean

The timeline hygiene and signal-to-noise engine. Who you follow shapes what
shows up in your feed, who you reply to first, and how clearly X understands
your niche.

**ToS-safe by design:** This skill never logs into X, scrapes follower lists,
or automates unfollowing. You import your own data, this skill classifies and
batches it, and you click Unfollow manually in safe daily batches.

Run the bundled script directly from this skill directory as a black box:

```bash
python3 scripts/cleaner.py summary --json
python3 scripts/cleaner.py import-archive following.js --json
python3 scripts/cleaner.py import-paste batch.txt --json
python3 scripts/cleaner.py heuristic-score --json
python3 scripts/cleaner.py apply-classifications decisions.json --json
python3 scripts/cleaner.py batch --cap 30 --json
python3 scripts/cleaner.py mark --handle example --status unfollowed --json
python3 scripts/cleaner.py promote-vip --limit 20 --json
```

Read `references/rubric.json` for bucket thresholds and safety guidelines.

## State directory

Resolve `$X_STATE` as `./.x-account/` if that directory exists in the active
workspace, otherwise `~/.gemini/config/x/`.

This skill shares `$X_STATE/coach.db` (SQLite) with `/x-coach` and the companion
local app, and writes `$X_STATE/cleaner.md` plus the marked `VIP_ENGAGE` block
inside `$X_STATE/plan.md`.

## Workflow

1. **Read positioning first.** Load `$X_STATE/voice.md`. If it does not exist,
   run `/x-voice` or ask for the user's positioning spine before classifying.
2. **Import (hybrid ToS-safe sources).**
   - **Full ID inventory:** Import X Data Archive `following.js` (Settings →
     Your account → Download an archive of your data → `data/following.js`).
     Note that `following.js` contains numeric user IDs and profile links only.
   - **Handles & bios:** Paste chunks directly from `x.com/<you>/following`
     (Display Name, `@handle`, bio) or CSV/TSV into `import-paste`.
     `cleaner.py` merges both sources without duplicates.
3. **Classify into 4 buckets (`references/rubric.json`).**
   - `VIP_ENGAGE` (85–100): high-signal niche leaders, peers, and collaborators.
   - `KEEP` (55–84): relevant to the positioning spine or genuinely valuable.
   - `MUTE` (30–54): borderline or noisy right now; mute without burning a bridge.
   - `UNFOLLOW` (0–29): off-niche, spam, engagement bait, or low signal.
   - Run `heuristic-score` for a fast offline baseline, then classify nuanced
     bios yourself using `voice.md` and save them with `apply-classifications`.
   - Never overwrite rows marked `protected=1`.
4. **Emit today's safe batch (default 30/day).**
   - Run `python3 scripts/cleaner.py batch --json` to get today's remaining
     manual triage queue with safe `https://x.com/<handle>` or
     `https://x.com/intent/user?user_id=<id>` links.
   - Never recommend unfollowing more than 40–50 accounts in a single day.
5. **Confirm & promote.**
   - Only run `mark --status unfollowed` after the user confirms they manually
     unfollowed those accounts.
   - Run `promote-vip` so `VIP_ENGAGE` accounts flow directly into
     `$X_STATE/plan.md` for `/x-plan` and `/x-comment`.

## Output format

Return a compact summary:

```
CLEANER  ·  412 tracked  ·  18 protected  ·  Today's budget: 30 left

BUCKETS:  VIP_ENGAGE 22 · KEEP 140 · MUTE 65 · UNFOLLOW 185 · UNCLASSIFIED 0

TODAY'S SAFE BATCH (first 10 of 30)
  1. @example1  (18/100)  off-niche promo  -> https://x.com/example1
  ...

Tell me which accounts you unfollowed (or want protected) and I will log them.
```
