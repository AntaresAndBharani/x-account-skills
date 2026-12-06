---
name: x-profile
description: >-
  Score an X (Twitter) profile out of 100 against a 12-part rubric and rewrite
  the highest-impact sections (bio, pinned post, display name, header, link) in
  fix-first order. Use when the user asks to optimize or score their X profile,
  rewrite their X bio, choose a pinned post, or review their profile
  positioning. Don't use for writing regular daily posts (use /x-post),
  building `voice.md` (use /x-voice), auditing post analytics CSVs (use
  /x-audit), or editing GitHub/LinkedIn bios.
---

# x-profile

Nobody reads your profile on purpose. They land on it from a reply or post they
liked, give it about four seconds, and either follow or leave. Those four
seconds are the bio's first line, the pinned post, and the last two things you
posted.

Rubric bundled with this skill: `references/rubric.json`.

## State directory

Resolve `$X_STATE` as `./.x-account/` if that directory exists in the active
workspace, otherwise `~/.gemini/config/x/`. Read `$X_STATE/voice.md` if it
exists so rewrites match the user's real voice and proof.

## Input

Ask the user to paste: display name, username, bio, website, pinned post text,
and their last ten posts — or share screenshots of the top of the profile plus
the first screen of posts. Never log into X on their behalf, never ask for a
password, and never scrape their profile.

## Score it

Read `references/rubric.json` (12 items, 100 points total). Score every item,
print the table, and give the total honestly. Most first-pass profiles land in
the 40s; a generous score helps nobody.

```
PROFILE SCORE  46/100

  bio_open           4/14   job titles, no reader, no outcome
  pinned_post        0/14   nothing pinned
  topic_consistency  6/12   4 of last 10 posts on-topic
  reply_presence     8/10   replies most days
  bio_proof          0/8    no number, nothing checkable
  header             2/8    default grey
  ...
```

## Rewrite in fix-first order

Fix in descending order of points lost so the highest-leverage copy comes
first:

1. **Bio (160 characters max).** First line: who you help and what changes, in
   words the reader uses. Give three options. Add one line of real, checkable
   proof (never fabricate a figure — use `{{your proof}}` if missing). Add what
   you post about only if room remains. No title stack, no "passionate about",
   no hashtag pile.
2. **Pinned post.** Either the user's best-performing post that still holds up,
   or a "start here" post for strangers: who you are, what you post, and one
   thing to read first. Draft through `/x-post` if writing fresh.
3. **Topic consistency.** If the last ten posts wander, state that plainly. A
   bio rewrite cannot fix it; two weeks of focused posting via `/x-plan` can.
4. **Header (1500x500).** One line of positioning or proof, keeping the
   bottom-left clear where the avatar overlaps it. Give the exact text and
   layout note.
5. **Display name (50 chars), photo (400x400), link.** Real name plus at most
   one clarifying word; a face readable at 40px in reply threads; one link
   matching the bio's promise.

## Output

Show the score table, then copy-ready rewrites in fix-first order, each run
through `/x-human`. Re-score honestly at the end and explain what the remaining
points require (usually a proven pinned post and weeks of on-topic posting,
which no rewrite can manufacture).

Nothing is saved to X by this skill. The user updates their profile manually.
