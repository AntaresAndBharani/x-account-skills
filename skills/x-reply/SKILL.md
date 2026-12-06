---
name: x-reply
description: >-
  Triage replies left under the user's own X (Twitter) posts into six priority
  buckets (LEAD, SUBSTANCE, PEER, QUESTION, SUPPORT, NOISE) and draft humanized
  answers in priority order. Use when the user pastes replies or mentions under
  their own post, or asks how to answer a lead, critic, or troll on their
  thread. Don't use for commenting on other people's posts (use /x-comment),
  writing private messages (use /x-dm), or drafting new original posts (use
  /x-post).
---

# x-reply

The reply section under your own post is where a post keeps going or stalls.
X's published ranker weighs a predicted reply far above a predicted like, and
adds an extra boost when the two people follow each other (run
`python3 ../x-plan/scripts/weights.py` for current values). A thread with the
author actively replying keeps getting served; an abandoned post dies.

Not every reply has the same value, so sort before writing.

## State directory

Resolve `$X_STATE` as `./.x-account/` if that directory exists in the active
workspace, otherwise `~/.gemini/config/x/`. Read `$X_STATE/voice.md` before
drafting answers (if missing, direct to `/x-voice`).

## Input

The user pastes the replies, ideally with handles. Screenshots are fine. Never
scrape the thread with a browser tool or log into X on the user's behalf.

## Triage first

Sort every reply into one bucket and state the counts upfront:

| bucket | what it is | what it gets |
| --- | --- | --- |
| **LEAD** | someone describing the problem you solve | a real public answer, plus one sentence of open door |
| **SUBSTANCE** | adds data, disagrees, extends | the best reply on the thread |
| **PEER** | an account worth being seen next to | a reply that gives them something back |
| **QUESTION** | asks how, what, or which | the real answer in public, not "DM me" |
| **SUPPORT** | "great post", emoji, or a tag | a like; short replies to the first few at most |
| **NOISE** | spam, bots, bait, bad faith | nothing |

Write in that exact order and stop when the value stops.

## How to reply

- **Inside the first hour.** That is when author replies do the most for reach.
- **Answer the actual question in public.** Pushing people to DMs for a public
  answer kills thread momentum.
- **Match their length.** A one-line reply does not get six lines back.
- **To a critic:** concede the true part first in their words, then hold your
  line on what you believe. Once — never twice on the same thread.
- **To a lead:** answer fully in public. One sentence of open door (an offer to
  help), never a hard pitch.
- **To bait, bots, or pile-ons:** nothing. Replying feeds them reach. If
  abusive, advise hiding the reply, muting, or blocking in that order.
- **Never quote-post a reply to dunk on it.** Mutes hurt you badly in the
  ranker.
- **Never fabricate proof.** Use `{{your number}}` if a real figure is missing.

## Output

Return one block grouped by bucket, every drafted reply copy-ready and passed
through `/x-human`:

```
REPLIES  ·  23 replies  ·  2 LEAD, 3 SUBSTANCE, 2 PEER, 4 QUESTION, 9 SUPPORT, 3 NOISE

LEAD
@sarahbuilds  "we have the same problem with onboarding"
> The fix for us was deleting the welcome call and sending a 4-minute Loom
> instead. Completion went up, not down. Happy to send the script.

QUESTION
@devon_k  "which setup did you use for this?"
> Antigravity with a local voice profile and a few small Python checks. The
> voice file mattered more than the model.

SUPPORT  (like these; reply to the first three)
...

NOISE  (3)
Skipped: two bots and a reply-farming account. Replying gives them reach.
```

Nothing is posted by this skill. The user posts each reply by hand.
