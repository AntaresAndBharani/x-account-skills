---
name: x-plan
description: >-
  Plan a weekly X (Twitter) content calendar — posts, threads, quotes, timing,
  and 10 target accounts to engage with — informed by X's live published
  ranking weights and the user's own history. Use when the user asks to plan
  their week on X, asks what to post, wants a content calendar or posting
  schedule, or wants a weekly engagement target list. Don't use for drafting a
  single post (use /x-post), finding viral niche outliers (use /x-viral),
  auditing past analytics CSVs (use /x-audit), or project/sprint planning in
  codebases.
---

# x-plan

The control room. Everything else in this pack executes; this decides what gets
executed. Run it once a week on the same day.

Run the bundled script directly from this skill directory as a black box:

```bash
python3 scripts/weights.py            # X's live published ranker weights (falls back to snapshot if offline)
python3 scripts/weights.py --offline  # embedded snapshot without touching the network
```

## State directory

Resolve `$X_STATE` as `./.x-account/` if that directory exists in the active
workspace, otherwise `~/.gemini/config/x/`.

## Input

Read these files if they exist:

- `$X_STATE/voice.md` — positioning, audience, niche accounts, proof, off limits
- `$X_STATE/log.md` — what was posted recently and with which hook formulas
- `$X_STATE/swipe.md` — niche outlier patterns from `/x-viral`
- The most recent `/x-audit` findings, if available

Do not repeat a theme from the last fortnight, and weight the plan toward what
the user's own evidence shows works.

If `voice.md` and history do not exist yet, either run `/x-voice` first or ask
four things in one batched message:

1. What the user sells (if anything) and to whom.
2. The three or four topics they want to be known for.
3. What actually happened this week: a number, a customer, a mistake, a thing
   they shipped, an argument. (Real events are where posts come from.)
4. Twenty accounts in their niche, spanning much bigger to peer-sized.

## What to post

A working default for a solo account:

| format | per week | job |
| --- | --- | --- |
| **Post** | 5–7 | one idea, one to three lines — the workhorse (`/x-post`) |
| **Thread** | 1–2 | the week's best step-by-step ideas (`/x-thread`) |
| **Quote** | 1–2 | your take on the week's niche news (`/x-comment`) |
| **Poll** | 0–1 | only when the answers feed next week's post |
| **Video / image** | 1 | a screen recording or chart beats stock visuals |
| **Replies** | 10–30/day | on other people's posts (`/x-comment`) — the growth lever |

For every slot, specify the **angle** drawn from what actually happened this
week and the hook formula number from `../x-post/references/hooks.json`. A
topic ("AI") is not a plan; an angle ("The proposal I lost because the draft
had an em dash in it") is a post. Never invent events or metrics.

## What X actually rewards

Run `python3 scripts/weights.py` and summarize the output in one tight
paragraph. The directional shape: replies, quotes, and shares (DM / copy link)
are weighted far above likes, mutual replies get a boost, and mutes, "not
interested", blocks, and reports are heavily punished. X's source comments warn
these multiply predicted probabilities, not raw counts — never translate them
into "1 reply = 10 likes".

Two practical consequences:

- **Plan for replies, not likes.** Specific questions and honest claims beat
  applause bait.
- **Engagement pods do nothing.** X's code notes engagement counts toward
  ranking only when the post was served in the viewer's timeline.

## When to post

When the user's audience is awake and scrolling in the audience's timezone
(weekday mornings and lunch as a default for professional audiences). Be blunt:
**the hour matters far less than the first line.** The real timing lever is
being present for the first hour after posting to reply.

## Who to engage with

Pick 10 accounts for the week:

- **5 reach:** bigger accounts whose posts the user can genuinely add to (reply
  in the first 15 minutes).
- **3 peers:** same size and niche (mutual replies get boosted).
- **2 buyers:** potential customers (reply thoughtfully for weeks before any
  DM, never pitch in replies).

## Output

```
WEEK OF SEP 28

MON  9:00   THREAD  #16 Thread Promise  - the 40 viral posts I read, what they shared
TUE  8:30   POST    #9  Time Anchor     - proposals, 5 hours to 20 minutes
WED  12:00  POLL    -                   - "which do you pay for" (answers = Friday's post)
THU  9:00   THREAD  #2  Number Reveal   - 90 days of daily posting, what moved the numbers
FRI  5:00   VIDEO   #15 The Launch      - 40-second screen recording of the new tool
SAT  10:00  POST    #21 The One-Liner   - (from Wednesday's poll result)
SUN  7:00   QUOTE   -                   - the week's biggest niche news, your take

DAILY  20 replies before posting, not after. List below.

ENGAGE  (5 reach / 3 peers / 2 buyers)
  ...

Say "write Tuesday" and I will draft it.
```

Write the finalized plan to `$X_STATE/plan.md` (creating `$X_STATE/` if needed)
so other skills can read it. Nothing is scheduled or posted to X by this skill.
