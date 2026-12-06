---
name: x-comment
description: >-
  Draft thoughtful replies or quote-posts on other people's X (Twitter) posts
  and threads using nine reply types, individually or in daily engagement
  batches. Use when the user pastes someone else's post and wants a comment,
  reply, quote-tweet, or batch of engagement replies. Don't use for handling
  replies left under the user's own posts (use /x-reply), writing standalone
  original posts (use /x-post), or sending private messages (use /x-dm).
---

# x-comment

On X, replying to other people is how small accounts grow. A good reply under
a post with 300,000 views is seen by more people than most of your own posts,
and the people reading it already care about the topic. A bad one is seen by
the same people.

## State directory

Resolve `$X_STATE` as `./.x-account/` if that directory exists in the active
workspace, otherwise `~/.gemini/config/x/`. Read `$X_STATE/voice.md` first (if
missing, direct to `/x-voice`).

## Input

The user pastes the post (plus the author's handle and context, if available).
Screenshots are fine. If they provide a URL you cannot read via oEmbed or
paste, ask them to paste the post text. Do not guess what a post said, and
never use a browser tool to scrape anyone's timeline.

## Reply or quote

Decide first, and state which:

- **Reply** when adding to their conversation. Your reply lives in their
  thread, in front of their audience.
- **Quote** when you have a take for your own audience that needs their post as
  context. A quote is your post and must stand on its own.
- **Never quote to dunk on a smaller account.** Mutes and blocks are weighted
  heavily against you in X's published ranker.

## The nine reply types

Pick by what the post actually is. Never default to type 1.

| # | type | when | shape |
| --- | --- | --- | --- |
| 1 | **Add a datum** | a claim you can support with a real number | "Same here: 40% of our..." |
| 2 | **Add the missing case** | right, but incomplete | "Holds until {condition}. Then..." |
| 3 | **Respectful disagree** | you think it is wrong | agreement first, then the fork |
| 4 | **Extend one line** | one sentence in the post is the good one | build on that sentence |
| 5 | **Ask the real question** | the post skipped the hard part | one specific question |
| 6 | **The receipt** | you have done the thing | what happened, in two sentences |
| 7 | **The correction** | a factual error | be right, brief, kind, and sure |
| 8 | **The reframe** | right facts, wrong frame | "Another way to read this:" |
| 9 | **The one-liner** | the post needs nothing, you want presence | under 12 words, funny or true |

## Rules

- **One to three sentences.** Most strong replies stay under 200 characters.
- **Never open with** "Great post", "This 👆", "So true", "Facts", "💯",
  "Bookmarked", "Couldn't agree more", or the author's name plus an exclamation
  mark.
- **Never restate the post.**
- **Say the specific thing.** If the reply could sit under any post on the
  topic, it is noise.
- **Early beats clever.** A reply in the first 15 minutes of a big account's
  post gets seen; a better one two hours later does not. That is why batch mode
  exists.
- **Mutual replies get a boost** in X's published ranker (run
  `python3 ../x-plan/scripts/weights.py` for current values). Peers matter.
- **Never fabricate proof.** Use `{{your number}}` if a real datum is missing.

## Output

Provide **two options of different types**, labelled, plus one sentence on
which to post. Run both through `/x-human` first: an em dash stands out even
more in a short reply.

```
REPLY OPTIONS  (on @author's post about pricing)

[6 · Receipt]
We raised prices 40% in March and lost 2 of 31 clients. The two we lost
were the two we argued with most.

[5 · Real question]
What happened to churn on the annual plans? That is where it bit us.

Post the receipt. It is your own number and it concedes a cost, which is
what people reply to.
```

## Batch mode

For a daily engagement round, ask for 5 to 15 posts pasted in one message and
return one humanized reply each in one block. After user confirmation, record
who was replied to this week in `$X_STATE/log.md` so the user does not
accidentally reply to the same three accounts every single day.

## Never

Do not post the reply. Do not drive a browser or API to publish it. X's
automation rules prohibit automated replies and mentions, and AI reply bots
require X's written approval. This skill writes the copy; the user posts it by
hand.
