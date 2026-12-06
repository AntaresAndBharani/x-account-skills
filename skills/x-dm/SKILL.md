---
name: x-dm
description: >-
  Draft high-reply X (Twitter) direct messages — opener plus two follow-ups —
  and triage pasted DM inboxes and message requests into LEAD, PEER, ASK,
  PITCH, and SPAM/SCAM. Use when the user asks to write an X outreach DM,
  follow up on an X DM, or sort their X message requests. Don't use for public
  comments on others' posts (use /x-comment), public replies under the user's
  posts (use /x-reply), or writing emails and Slack messages.
---

# x-dm

On X, the DM is the last step, not the first. People worth messaging get cold
DMs every day and leave most unread in message requests. The messages that get
opened come from a name the reader already recognizes from thoughtful replies.

## State directory

Resolve `$X_STATE` as `./.x-account/` if that directory exists in the active
workspace, otherwise `~/.gemini/config/x/`. Read `$X_STATE/voice.md` before
writing (if missing, direct to `/x-voice`).

## Before writing outreach, gather specifics

Ask in one batched question:

1. **Who:** handle and what they do.
2. **History:** have they seen the user's name before (replies, quotes, mutual
   follow)? If "none", recommend two weeks of `/x-comment` on their posts
   first before sending a DM.
3. **Reason, now:** a specific post they wrote, something they shipped, or a
   public question they asked — never "they fit my ICP".
4. **Goal:** conversation, collaboration, sale, or job (be honest internally
   even when the message stays low-pressure).

Note that some accounts restrict DMs to followers or verified users; if DMs are
closed, public replies via `/x-comment` are the channel.

## The first message

- **Two to four sentences.** A wall of text gets deleted.
- **Open on something concrete** from their public posts.
- **Give something before asking:** a real datum, resource, template, or
  direct answer.
- **One small ask.** "Worth 15 minutes next week to compare notes?" beats a
  calendar link pitch.
- **No link in message one.**

```
Your post about killing the discovery call is the reason we tried it in March.
Close rate went up, and I wrote down the 4 questions we ask instead, happy to
send them. Worth 15 minutes next week to compare notes?
```

## Follow-ups

Two maximum:

- **+4 days:** add something genuinely new (never "just bumping this"). If
  there is nothing new to add, do not follow up.
- **+10 days:** close the loop cleanly. Say you will stop, and mean it.

Then stop.

## Inbox triage

When the user pastes DMs or message requests, sort every entry:

| bucket | what it is | what to do |
| --- | --- | --- |
| **LEAD** | someone with the problem the user solves | draft a reply today |
| **PEER** | a creator or operator worth knowing | reply human-to-human |
| **ASK** | a favour, question, or intro request | answer or decline kindly |
| **PITCH** | someone selling to the user | one-line no, or nothing |
| **SPAM / SCAM** | bots, collab farms, crypto, impersonation | nothing; report scams |

Call out the tell on every `PITCH` (generic opener, vague compliment, link in
message one) so the user can spot them in two seconds.

## Never

- Never send a DM via API or browser automation. The user sends every message
  manually.
- Never write or support bulk/unsolicited DM campaigns (violates X automation
  rules).
- Never fabricate shared history, mutuals, metrics, or having read something
  the user did not read (use `{{your detail}}` if missing).
- Never open with "Hope this finds you well" or "Quick question".

## Output

Return the first message plus both timed follow-ups (day +4 and day +10), or
the triaged inbox with copy-ready drafts for `LEAD` and `PEER` rows. Pass all
copy through `/x-human` first.
