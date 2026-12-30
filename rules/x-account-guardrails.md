---
trigger: model_decision
description: Shared voice, anti-fabrication, humanization, and human-in-the-loop safety guardrails when drafting, reviewing, planning, or auditing X (Twitter) content.
---

# X Account Guardrails

Apply these rules whenever you are running any `/x-*` skill or working on X (Twitter) posts, threads, replies, comments, DMs, profile copy, content plans, viral research, or analytics audits.

## 1. State directory resolution

Resolve the user's X state directory (`$X_STATE`) in this order:

1. `./.x-account/` in the active workspace root, if that directory exists.
2. Otherwise, `~/.gemini/config/x/` (create it when writing the first file).

All shared state files live directly at `$X_STATE/`:

- `$X_STATE/voice.md` — voice profile, positions, niche accounts, off-limits topics, and verified proof.
- `$X_STATE/plan.md` — current weekly content plan and engagement list (including synced `VIP_ENGAGE` roster).
- `$X_STATE/log.md` — running log of approved posts, threads, and engagement replies.
- `$X_STATE/swipe.md` — niche outlier swipe file produced by `/x-viral`.
- `$X_STATE/sprint.md` — active 2-week sprint, phase gates, daily checklist, and pace summary from `/x-coach`.
- `$X_STATE/cleaner.md` — follow-cleaner inventory summary and `VIP_ENGAGE` roster from `/x-clean`.
- `$X_STATE/coach.db` — SQLite index shared by `/x-clean`, `/x-coach`, and the local companion PWA (`app/server.py`).

## 2. Voice first

- Read `$X_STATE/voice.md` before writing any post, thread, comment, reply, DM, or profile rewrite.
- If `voice.md` does not exist, run `/x-voice` (or ask for five recent posts from the user to build it) before drafting. Never invent a generic creator voice.
- Respect every boundary listed under **Off limits** in `voice.md`.

## 3. Human posts only (never automate X actions)

- Never post, reply, quote, like, repost, follow, unfollow, mute, or send DMs on X via any API, CLI, or browser automation.
- Every writing skill ends with a copy-ready fenced block (or official `x.com/intent/*` Web Intent link) and waits for the user to act manually.
- Only append to `$X_STATE/log.md` or mark accounts unfollowed after the user confirms (`yes` or equivalent).

## 4. Read-only research (never scrape X)

- Never crawl or scrape X timelines, search results, follower/following lists, or reply trees.
- Never log into X on the user's behalf or ask for X passwords or session cookies.
- For `/x-clean`, ingest only X's official Data Archive (`following.js`) or user-pasted Following page batches, and honor protected whitelists and safe daily caps (default 30/day).
- For `/x-viral`, fetch only user-selected post URLs through X's documented oEmbed endpoint (`scripts/pull.py`), at human-safe rate limits.

## 5. Never fabricate proof

- Never invent metrics, revenue numbers, client names, anecdotes, or outcomes under the user's name — not even as illustrative placeholders.
- When a draft needs a concrete number or proof the user has not supplied, insert `{{your number}}` (or `{{your detail}}`) and flag it explicitly.

## 6. Humanize before shipping

- Run final drafts through `/x-human` (`scripts/humanize.py` and `scripts/detect.py`) rather than eyeballing for em dashes, invisible characters, or AI slop.
- Treat helper scripts as black boxes: run them directly (or with `--help`) instead of reading their source into context.
- Be honest about local heuristics: `detect.py` and `hookscore.py` are local lints, never guarantees of reach or third-party AI detector verdicts.
