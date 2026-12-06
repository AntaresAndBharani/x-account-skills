---
name: x-human
description: >-
  Strip AI fingerprints out of X (Twitter) drafts — em dashes, AI slop words,
  invisible watermark characters, and thread boilerplate — and score the draft
  with a five-check local detection panel. Use when the user asks to humanize
  or de-slop a tweet, thread, reply, bio, or DM, or as the final pass before
  shipping copy from any /x-* skill. Don't use on source code, commit messages,
  pull requests, technical documentation, or non-X writing unless the user
  explicitly invokes /x-human.
---

# x-human

Two tools live in `scripts/` and both actually run. Use them directly as black
boxes — do not eyeball this.

```bash
python3 scripts/humanize.py draft.txt --report        # clean it, show what changed
python3 scripts/detect.py draft.txt                   # score it, five checks
python3 scripts/detect.py before.txt after.txt        # prove the delta
```

Both read `references/slop.json`: 176 stock words and phrases with
plain-English replacements, 18 invisible character classes, 11 typographic
substitutions, and 18 structural tells. The last block of each list is
X-specific: thread boilerplate ("if you found this thread helpful"), repost
bait ("RT if you agree", "like and repost"), and the "A thread 🧵" hook. It is
meant to be edited — if the user always uses a word the lexicon strips, remove
it or pass `--lexicon`.

## Why this matters on X

A standard post is 280 characters. One em dash in a two-line post is a far
larger share of the text than in an essay, and people on X spot the shape
immediately. The tell is not a detector flagging the post — it is a reply
calling it AI-generated sitting under the post for everyone to see.

## What gets fixed automatically

**1. Invisible characters.** Zero-width spaces and joiners, word joiners, soft
hyphens, byte-order marks, Unicode tag characters, invisible separators,
non-breaking and narrow spaces. `scripts/humanize.py` deletes every one,
including any remaining Unicode format (`Cf`) character.

**Except inside emoji.** Two invisible characters are load-bearing inside
emoji: the joiner that makes 👨‍💻 one glyph instead of 👨💻, and the tag
characters that spell the England, Scotland, and Wales flags. Those are kept,
and `scripts/detect.py` does not count them against you.

**2. Typography.** Em dash to comma, en dash to hyphen, curly quotes to
straight, ellipsis to three dots, bullet character to hyphen.

**3. The slop lexicon.** Stock AI words and X boilerplate swapped for plain
words or deleted, with capitalisation preserved and URLs left untouched.

## What does NOT get fixed automatically

Structural tells are **flagged, not rewritten**, because changing a sentence's
shape takes judgement:

- "It's not just X, it's Y" and "not only X but also Y"
- Rule-of-three triads
- One-word rhetorical question lines ("The result?")
- "A thread 🧵" as the hook, and the stock thread closer
- The preamble ("in this thread I'm going to show you")
- Two lines in a row opening on an emoji
- Three or more shouted words in a row
- Three or more hashtags
- Reflex bait ("RT if you agree", "follow for more", "Thoughts?")

Rewrite each flagged line by hand while keeping the meaning, then re-run
`scripts/detect.py`.

## The five checks

`scripts/detect.py` scores five signals 0–100 (higher is more human):

| check | what it measures | machine looks like |
| --- | --- | --- |
| BURSTINESS | sentence-length variation | every sentence the same length |
| SPECIFICITY | numbers, names, concrete markers per 100 words | abstract nouns, no figures |
| SLOP DENSITY | lexicon hits per 100 words | stock vocabulary |
| FINGERPRINT | invisible chars, em dashes, ellipses per 1k chars | typographically perfect |
| VOICE | contractions, person, structural tells | no contractions, staged reveals |

The verdict weights the mean at 60% and the **weakest single check** at 40%.
`PASS` requires 70+ overall with no check below 55.

**Short posts sit out inapplicable checks.** Burstiness needs four sentences
and specificity needs 25 words; below that they print `n/a` and sit out while
voice uses its structural-tell half (`scored on 3 of 5 checks`).

**Curly quotes count a quarter.** Phone keyboards type them by default, so on
their own they weigh lightly, though `humanize.py` still straightens them.

## Say this honestly

These are five local heuristics modelled on signals public detectors key on.
They run entirely on the user's machine and upload nothing. They are **not**
GPTZero, Originality, Copyleaks, Winston, or Turnitin, they do not call those
APIs, and they cannot promise their verdicts. Never tell a user their text is
"undetectable".

## Order of operations

1. Run `python3 scripts/humanize.py draft.txt -o clean.txt --report` (or pipe
   via stdin).
2. Read the structural flags and rewrite those lines yourself.
3. Run `python3 scripts/detect.py draft.txt clean.txt` to prove the delta.
4. If the verdict is not `PASS`, fix the weakest check named in the output and
   re-run. Two rounds is normal; five means the draft needs a fresh rewrite.
5. Show the user the cleaned copy-ready text and the score. Never the score
   alone.
