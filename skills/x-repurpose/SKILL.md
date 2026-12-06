---
name: x-repurpose
description: >-
  Turn one long-form asset — a video transcript, podcast, newsletter, blog
  post, LinkedIn post, or call summary — into a week of standalone X (Twitter)
  posts and one thread. Use when the user shares or pastes long-form content
  and asks to repurpose it into tweets, X posts, or a thread. Don't use for
  drafting a single post from a short raw idea (use /x-post), building one
  standalone thread from an outline (use /x-thread), or summarizing codebases
  and technical specs.
---

# x-repurpose

One strong long-form asset holds five to eight standalone X posts and one
thread. Most people post a single link to it and throw the rest away.

## State directory

Resolve `$X_STATE` as `./.x-account/` if that directory exists in the active
workspace, otherwise `~/.gemini/config/x/`. Read `$X_STATE/voice.md` before
drafting (if missing, direct to `/x-voice`).

## Input

A transcript, article, newsletter, script, LinkedIn post, or call summary. If
the user shares a URL you cannot fetch cleanly, ask them to paste the text.
Read the entire source before extracting anything, and never invent facts or
numbers that are not in the source or `$X_STATE/voice.md`.

## Extract, do not summarise

A summary is not an X post. Pull out pieces that survive completely on their
own:

| pull | what it is | becomes |
| --- | --- | --- |
| **Claims** | sentences that would spark an honest debate | `#1 Contrarian` or `#21 One-Liner` |
| **Numbers** | figures, costs, durations, percentages | `#13 Statistic` or `#9 Time Anchor` |
| **Stories** | a person, a scene, a cost | `#3 Cost Confession` or a short thread |
| **Mechanisms** | "the way this works is..." | a thread, one step per post |
| **Mistakes** | anything that went wrong | `#17 The Regret` |
| **Lines** | sentences already quotable verbatim | standalone one-liner post |

List what you extracted with counts before writing any drafts. If the source
yields fewer than four distinct extracts, say so plainly — squeezing a week of
posts from a thin source produces filler.

## Build the week

Each extract becomes a standalone post. Assume the reader has never seen the
original asset and never will — never write "as I mentioned in my latest video".

- Assign varied hook formulas from `../x-post/references/hooks.json` so six
  posts from one source do not share the same rhythm.
- Put the strongest claim first in the week and the mechanism thread midweek.
  Put any link to the original asset in a reply under the thread's final post.
- When repurposing from LinkedIn, cut to the one sharp sentence that carries
  the idea; LinkedIn rewards expansion, X rewards compression.

## Output

First present the extraction counts and weekly map:

```
SOURCE: "Why we killed discovery calls" (18 min, 3,400 words)

FOUND  4 claims, 6 numbers, 2 stories, 3 mechanisms, 1 mistake, 5 lines

WEEK
MON  #1  Contrarian    Discovery calls are a tax you pay for a bad website.
TUE  #9  Time Anchor   We got 6 hours a week back by deleting one calendar link.
WED  THREAD            The 4-question form that replaced the call, one question per post.
THU  #21 One-Liner     Nobody books a call to learn your price.
FRI  #3  Cost          $9,000 of pipeline, lost to a "quick call" that never happened.

Say "write Monday" and I will draft it.
```

Then draft on request, **one slot at a time**, running each through `/x-post`
(or `/x-thread`) and `/x-human`. Do not dump six finished posts at once — they
flatten into the same cadence and the user edits none of them. Nothing is
posted automatically.
