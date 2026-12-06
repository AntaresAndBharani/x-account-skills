---
name: x-viral
description: >-
  Reverse-engineer outperforming posts in the user's X (Twitter) niche by
  outlier multiple over each account's own median, break down hook, structure,
  and format, build a swipe file, and recreate the top three winners in the
  user's voice. Use when the user wants to find viral formats, reverse-engineer
  niche accounts, build `swipe.md`, or analyze why posts outperformed. Don't
  use for auditing the user's own analytics CSV (use /x-audit), planning a
  weekly schedule (use /x-plan), or drafting a post from a raw idea (use
  /x-post).
---

# x-viral

The research skill. Everything else in this pack writes; this one measures what
is actually outperforming in the user's niche first, then recreates the top
shapes in their voice. Run it monthly — formats on X last a season.

Run the two bundled scripts directly from this skill directory as black boxes:

```bash
python3 scripts/pull.py urls.txt > swipe.tsv               # URLs you picked -> exact text, format, date
python3 scripts/swipe.py swipe.tsv --out "$X_STATE/swipe.md"  # rank, break down, write swipe file
```

## State directory

Resolve `$X_STATE` as `./.x-account/` if that directory exists in the active
workspace, otherwise `~/.gemini/config/x/`. Read `$X_STATE/voice.md` before
recreating posts (if missing, direct to `/x-voice`).

## The core rule: outlier multiple, not raw views

**Raw numbers are not evidence.** An account with 900,000 followers getting
400,000 views had an ordinary Tuesday. An account with 6,000 followers getting
400,000 views found something copyable.

`scripts/swipe.py` ranks on the **outlier multiple**: a post's views divided by
that account's own median. Above 3x is a real signal; under 1.5x is normal day
noise.

## Step 1: pick the accounts

Ask the user for 6 to 10 accounts (or propose from `$X_STATE/voice.md` under
**My niche** and get approval):

- **4 direct:** same niche, same audience, slightly ahead of the user.
- **3 adjacent:** different niche, same audience (formats often arrive here first).
- **2–3 outsized:** much larger, for format only — never for tone or cadence.

Also ask for the user's own **Bookmarks** — already filtered by their taste.

## Step 2: collect URLs and public counts by hand

For each account, ask the user to collect the **last 10 to 15 posts in order**,
dull ones included (cherry-picking hits inflates the median and hides true
outliers). For each post, copy its URL and read the public view count (plus
likes, replies, reposts if handy).

Non-negotiable boundaries:

- **Never scrape X.** X's Terms prohibit crawling or scraping without written
  consent. Do not run crawlers, scraping services, background loops, or
  automated browser timeline scraping.
- **Never log into X on the user's behalf** or ask for passwords or cookies.
- **Copy the shape, never the words.** Attribute every row to its account.

## Step 3: pull exact text via oEmbed

```bash
python3 scripts/pull.py urls.txt > swipe.tsv
```

`scripts/pull.py` calls X's documented oEmbed endpoint (`publish.x.com/oembed`),
one request per second, capped at 100 per run, with no auth or cookies. It fills
exact text, line breaks, account, date, and format (`text`, `media`, `link`,
`long`). Because oEmbed does not return counts, have the user fill in the
`views` column (and optionally `likes`, `replies`, `reposts`) in `swipe.tsv`.

## Step 4: rank and break down

```bash
python3 scripts/swipe.py swipe.tsv --out "$X_STATE/swipe.md"
```

For each post, `swipe.py` computes the outlier multiple against that account's
median and classifies:

| dimension | values |
| --- | --- |
| **hook** | formula from `../x-post/references/hooks.json` (21) + hook score |
| **structure** | one line, one paragraph, short lines, list, long post, thread |
| **format** | text, media, link, long |

It compares the top third against the bottom third across all three. Accounts
with fewer than 5 rows (`--min-posts`) are skipped rather than ranked on noise.

## Step 5: report findings honestly

Report three things clearly:

1. **Over-indexing hook formulas** in the top third, with counts.
2. **Structural differences** between top third and bottom third (hook word
   count, one-line vs list, media vs text, links).
3. **Unclassified hooks.** Read these carefully by hand — they are either noise
   or an emerging formula not yet in `hooks.json`.

Always state the sample size plainly: 40+ posts across 6+ accounts supports a
pattern; 12 posts is only a first look.

## Step 6: recreate the top three in the user's voice

For the top three winners, draft **the user's own version** using their real
proof, stories, and audience from `$X_STATE/voice.md` (never fabricate metrics;
use `{{your number}}` if missing):

```
FOUND   @someaccount · 6.4x · #7 The Hottest New · one line · text
        "The hottest new design tool is a text file."
SHAPE   The hottest new {familiar category} is {unexpected thing}.
YOURS   The hottest new marketing hire is a skill file.
```

Keep only the structural frame — none of the original phrasing. Run every
recreated post through `/x-post` (`count.py` + `hookscore.py`) and `/x-human`
before showing it.

## Output

Show the ranked list, the three findings, unclassified hooks, and three
copy-ready recreated posts. Confirm `$X_STATE/swipe.md` was written so
`/x-post` and `/x-plan` can draw from it. Nothing is posted, liked, followed,
or messaged by this skill.
