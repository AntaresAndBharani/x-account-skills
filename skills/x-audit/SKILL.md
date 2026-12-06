---
name: x-audit
description: >-
  Audit the user's X (Twitter) analytics CSV export or post log to find which
  hook formulas, lengths, and formats actually drove engagement, replies,
  shares, bookmarks, and follows — with sample sizes on every claim. Use when
  the user shares an X analytics CSV or past post metrics and asks what worked,
  why posts flopped, or whether links/threads help their account. Don't use for
  researching other people's viral posts (use /x-viral), scoring profile
  bios (use /x-profile), or general code/security audits.
---

# x-audit

The only honest source of what works for an account is that account. Every rule
in every X guide, including this pack, is a prior. The user's own last 30+
posts are the evidence.

Run the bundled script directly from this skill directory as a black box:

```bash
python3 scripts/audit.py account_analytics_content.csv
python3 scripts/audit.py export.csv --min-impressions 200 --json
```

## State directory

Resolve `$X_STATE` as `./.x-account/` if that directory exists in the active
workspace, otherwise `~/.gemini/config/x/`. Also read `$X_STATE/log.md` if it
exists — it records which hook formulas the user intentionally shipped.

## Input

In order of preference:

1. **X Analytics CSV export:** on desktop, `x.com/i/account_analytics` ->
   Export (Premium feature). `scripts/audit.py` matches column names loosely so
   both current exports and older `analytics.twitter.com` CSVs parse cleanly.
2. **Manual spreadsheet/CSV:** post text, impressions, plus likes/replies/reposts
   (20+ rows is enough for a first pass).
3. **Screenshots:** transcribe the visible posts and metrics into a temporary
   CSV and run `scripts/audit.py` on it.

Never log into X on the user's behalf or scrape their analytics dashboard.

## What it measures (and why not raw impressions)

Impressions mostly reflect follower count. `scripts/audit.py` ranks on
normalised performance signals:

| metric | what it tells you |
| --- | --- |
| **Engagement rate** | whether the post earned the reach it got |
| **Replies per 1k impressions** | whether it started conversation (heavily rewarded by X's ranker) |
| **Shares per 1k** (reposts + shares) | whether it travelled (DM and copy-link shares rank very high) |
| **Bookmarks per 1k** | whether readers saved it as useful |
| **Follows per 1k** | whether it made strangers want more |

Posts below the impression noise floor are excluded from ranking, and replies
to other people (rows starting with `@`) are counted and set aside so heavy
replying does not skew post averages.

## Finding real patterns

`scripts/audit.py` groups posts by hook formula (classified with
`../x-post/references/hooks.json`), length bucket, and format (text-only vs
containing a link/media), flagging groups at `>= 1.4x` or `<= 0.7x` of the
rest with sample size `n` and confidence (`weak` / `moderate` / `solid`). It
checks **day of week last**, and only prints it when nothing else separates.

Layer qualitative judgement on top by comparing the top 5 and bottom 5 side by
side:

- **Topic:** which themes appear in the top 5 vs bottom 5?
- **First-hour presence:** did the user reply to comments in the first hour?
- **Stance:** sharing real cost/lessons vs trying to look impressive?

**Let their data answer the link question.** If link/media posts trail
text-only posts substantially with `n >= 5`, call it out for this account. If
there is no gap, links are fine for them.

State every finding with its sample size and confidence honestly. If there are
fewer than 12 posts above the floor, say it is too early for conclusions rather
than inventing patterns.

## Output

```
AUDIT  ·  38 posts  ·  Jul 01 - Aug 28  ·  15 replies set aside

TOP BY ENGAGEMENT RATE
    5.8%    8.6 rep/1k    8.6 shr/1k     5,705 imp  "$4,000 is what one bad hire cost me."
    ...

WHAT THE DATA SAYS
  1. format = text only: 2.7% vs 0.8% for everything else (3.3x, above). n=26, solid.
  2. hook formula = Cost Confession: 3.9% vs 1.9% (2.0x, above). n=4, weak.
  Day of week shows nothing. Stop optimising it.

STOP:     link-first posts. Put the link in a reply for the next ten and re-run.
DO MORE:  the posts where you paid a cost, with the number in line 1.
```

Hand the concrete `STOP` and `DO MORE` conclusions directly into `/x-plan` so
next week's calendar is driven by the account's own evidence.
