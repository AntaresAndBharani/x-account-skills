---
name: x-voice
description: >-
  Set up, inspect, or update the user's X (Twitter) voice profile (`voice.md`)
  and initialize the local X state directory (`./.x-account/` or
  `~/.gemini/config/x/`). Use when the user wants to onboard to
  x-account-skills, build `voice.md` from sample posts, update their X tone,
  niche accounts, off-limits rules, or verified proof, or verify the bundled
  Python tools work. Don't use for drafting posts (use /x-post), optimizing an
  X bio (use /x-profile), humanizing a draft (use /x-human), or writing code
  style guides.
---

# x-voice

Every other skill in this pack reads `voice.md`. Without it, drafts come out
sounding like generic timeline copy. This skill builds or updates `voice.md`
from real evidence — ideally the user's own past posts — and sets up the state
directory the rest of the pack shares.

Template bundled with this skill: `assets/voice.md`.

## State directory resolution

Check where state should live before reading or writing:

1. If `./.x-account/` exists in the active workspace, use `./.x-account/`.
2. Otherwise default to `~/.gemini/config/x/` for global use across workspaces.
3. If the user explicitly asks to keep their X account files inside the current
   repository (for example, for a dedicated brand repo or Remote Agents), create
   `./.x-account/` instead.

Confirm the chosen path (`~/.gemini/config/x/voice.md` or
`./.x-account/voice.md`) before writing.

## Decision tree

- **No `voice.md` exists yet:** run **First-time setup**.
- **`voice.md` already exists:** read it first, summarize what is filled in or
  missing (especially **Proof I can use**, **My positions**, and **Off limits**),
  and ask what the user wants to refine or add.
- **User asks to test/verify setup:** run **Tool self-check** below.

## First-time setup

Ask the user for **five of their own recent X posts** that actually sound like
them — pasting real posts produces a far better voice profile than answering a
questionnaire from scratch.

In the same single batched question, ask only for what posts alone cannot tell
you:

1. **Scope:** global (`~/.gemini/config/x/`, default) or workspace-local
   (`./.x-account/`).
2. **Handle & positioning:** name/handle, one-sentence summary of what they do,
   exact target reader, and what they sell (if anything).
3. **5 recent posts** (or, if starting from scratch, a short note on tone,
   capitalisation, line length, and emoji use).
4. **Off limits & real proof:** anything they will not post about, and 2 to 5
   real numbers, stories, or outcomes they are comfortable sharing publicly.

## Inferring voice from sample posts

When the user pastes sample posts, inspect them closely instead of guessing:

- **Capitalisation:** sentence case, all lowercase, or mixed.
- **Line structure:** single punchy lines, short stacked lines, or tight
  paragraphs.
- **Vocabulary & rhythm:** recurring words, contractions, punctuation habits,
  sentence length variation, swearing level, emoji frequency.
- **Positions:** strong opinions or contrarian patterns already visible in the
  samples.

Fill `assets/voice.md` faithfully from those observations and the user's
answers. Leave unknown slots blank rather than inventing filler.

## Rules

- **Never fabricate proof, handles, clients, or sample posts.** If the user has
  no verified numbers yet, leave **Proof I can use** empty and note that
  `/x-post` and `/x-thread` will emit `{{your number}}` until real proof is
  added.
- **Never scrape X or ask for X credentials.** The user pastes their own posts.
- **Keep `voice.md` readable and editable.** Plain Markdown matching
  `assets/voice.md`, no YAML clutter.

## Tool self-check (optional or on first install)

Confirm Python 3 is available and the core sibling tools run cleanly without
errors (treat scripts as black boxes — run `--help` or a one-line stdin check):

```bash
python3 --version
printf 'Test post for X.\n' | python3 ../x-post/scripts/count.py -
```

## Output

Show the full `voice.md` written to `$X_STATE/voice.md`, list any sections left
blank for later, and suggest the logical next skill:

- `/x-post` to draft a first post in their voice,
- `/x-profile` to score their profile against the 12-part rubric, or
- `/x-plan` to map out the week.
