---
name: x-thread
description: >-
  Build a multi-post X (Twitter) thread with a scored opening hook, one idea
  per post cut to X's weighted character count, and a clear closing ask. Use
  when the user asks for a thread, tweetstorm, or has a step-by-step or
  list-shaped idea that does not fit one post. Don't use for a single claim or
  single post (use /x-post), repurposing a long video/article into a full week
  of content (use /x-repurpose), or commenting on someone else's thread (use
  /x-comment).
---

# x-thread

A thread is a list that people read one post at a time, and most of them stop
after the first. Build it as one strong post with a sequel.

Run the bundled script directly from this skill directory as a black box:

```bash
python3 scripts/thread.py draft.txt              # cut it, count every post, lint it
python3 scripts/thread.py draft.txt --number     # add 1/7, 2/7 ... (counted in the length)
python3 scripts/thread.py draft.txt --pack       # merge short paragraphs into one post
```

Posts break at your own `---` lines first, then at paragraphs, then at
sentences. A sentence longer than a whole post is the only thing split between
words, and it is flagged when it happens.

## State directory

Resolve `$X_STATE` as `./.x-account/` if that directory exists in the active
workspace, otherwise `~/.gemini/config/x/`. Read `$X_STATE/voice.md` before
writing (if missing, direct to `/x-voice`).

## Thread, long post, or single post

Decide this before writing anything, and tell the user which one and why:

| the idea | format |
| --- | --- |
| one claim | a single post (`/x-post`) |
| one argument that needs room, no natural steps | a long post, if the user has Premium (`/x-post --premium`) |
| steps, a list, a sequence, a story with beats | a thread |

The most common way a thread fails is being one claim cut into eight pieces. If
that is what the user has, say so and hand it to `/x-post`.

## Structure

5 to 12 posts. Under 3 is a post. Past about 15, fewer people finish it than
read post 2.

```
1        THE HOOK      stands completely alone. The payoff, promised
                       specifically. Formula from ../x-post/references/hooks.json,
                       usually #16 Thread Promise, #2 Number Reveal, or #5 The List.
2        THE STAKE     why the reader should care, or the proof you are
                       the one to say it. The second most-read post.
3..N     ONE IDEA EACH a line of claim, a line or two of why. Short.
N+1      THE RECAP     the whole thread as a list, so a screenshot of it works.
LAST     THE ASK       one: follow, a keyword, or the link. One.
```

## Rules

- **Post 1 is 80% of the result.** Score it with
  `python3 ../x-post/scripts/hookscore.py --hook "..."` before writing the rest.
- **No "A thread 🧵" as the hook.** X shows it is a thread. Spend line 1 on the
  payoff. `scripts/thread.py` flags it.
- **Every post must survive being seen alone.** Middle posts surface on their
  own in timelines.
- **Numbering is optional.** It helps a list and costs 5 to 7 weighted
  characters per post. `--number` counts it for you.
- **Links go last.** A link in post 2 is an exit before the payoff.
- **The recap is the post people screenshot.** Make it standalone.
- **Humanize every post.** Run the draft through `/x-human` before cutting it.
  Thread boilerplate ("if you found this thread helpful, follow me...") is in
  the slop lexicon for a reason.
- **Never fabricate proof.** Use `{{your number}}` if a real figure is missing.

## Output

Show the thread from `scripts/thread.py`, each post copy-ready with its
weighted count, then the lints and what you fixed. Then:

```
THREAD READY  ·  8 posts
hook:      #16 Thread Promise (score 78 STRONG)
checks:    all posts fit · no mid-sentence breaks · link in the last post only
humanizer: 11 artefacts stripped across 8 posts

Reply "yes" to log it, or tell me which post to change.
```

Nothing is posted by this skill. The user posts post 1 and replies with the
rest (or uses X's `+` composer). On `"yes"`, log post 1 to `$X_STATE/log.md`
with the date and hook formula.
