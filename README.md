# x-account-skills

Fourteen Google Antigravity skills, one model-triggered guardrail rule, eleven
zero-dependency Python 3 tools, and a zero-dependency local PWA backed by `agy`
CLI to run and grow an X (Twitter) account from 0 to 10K in your own voice.
Free, MIT, no signup, no X API key, nothing to scrape.

They build your voice profile, write posts from 21 scored hook formulas, cut
threads to X's exact weighted character count, draft comments and replies,
score your profile, plan your week against X's published ranking weights,
reverse-engineer niche outliers, audit your analytics CSV, and strip AI
fingerprints before anything goes out.

**Nothing is posted until you post it.** These skills write. You publish.

See [`docs/architecture.md`](docs/architecture.md) for the runtime, local PWA, and CI/automation architecture map.

## Install in Antigravity

### Option 1: Install as an Antigravity Plugin (Recommended)

Via the Antigravity CLI:

```bash
agy plugin install https://github.com/AntaresAndBharani/x-account-skills
agy plugin list
```

Or install manually by cloning into Antigravity's plugins folder:

```bash
# Global (all workspaces — App, CLI, IDE)
git clone https://github.com/AntaresAndBharani/x-account-skills.git \
  ~/.gemini/config/plugins/x-account-skills

# Or workspace-local (single repository)
git clone https://github.com/AntaresAndBharani/x-account-skills.git \
  .agents/plugins/x-account-skills
```

Installing as a plugin loads all twelve `/x-*` skills **and** the
model-triggered `rules/x-account-guardrails.md` rule.

### Option 2: Install Standalone Skills (No Plugin Wrapper)

Copy the skill folders directly into your global or workspace skills folder
(works in Antigravity App, CLI, IDE, and Remote Agents):

```bash
git clone https://github.com/AntaresAndBharani/x-account-skills.git

# Global (all workspaces)
mkdir -p ~/.gemini/config/skills
cp -r x-account-skills/skills/x-* ~/.gemini/config/skills/

# Or workspace-local (also auto-loads in Antigravity Remote Agents)
mkdir -p .agents/skills
cp -r x-account-skills/skills/x-* .agents/skills/
```

## First step: build your `voice.md`

Run `/x-voice` in Antigravity and paste five of your own recent posts (or copy
[`skills/x-voice/assets/voice.md`](skills/x-voice/assets/voice.md) and fill it
in by hand).

### State directory resolution

Every skill resolves your state directory (`$X_STATE`) in this order:

1. `./.x-account/` in the active workspace, if that directory exists (ideal for
   a dedicated brand repo or Remote Agents).
2. `~/.gemini/config/x/` globally across all workspaces (default).

Your shared personal files live directly inside `$X_STATE/`: `voice.md`,
`plan.md`, `log.md`, `swipe.md`, `sprint.md`, `cleaner.md`, and `coach.db`
(SQLite index shared with the companion local PWA).

## The fourteen skills

| command | role | what it does |
| --- | --- | --- |
| `/x-voice` | Voice Setup | Builds or updates `voice.md` from five of your own posts, initializes `$X_STATE`, and verifies Python tools work. |
| `/x-coach` | Growth Sprint Coach | Runs a 4-phase, 26-sprint 2027 roadmap (0→10K) with S-curve pacing, phase gates, daily 30–45m checklists, and starter niche presets (`quant-ai-cs-math`). |
| `/x-clean` | Follow Cleaner | Hybrid ToS-safe follow audit (`following.js` + pasted Following batches), 4-bucket triage, protected whitelist, safe daily batch cap (30/day), and VIP promotion to `plan.md`. |
| `/x-post` | Post Writer | One idea into a single post. Three scored hooks from [21 formulas](skills/x-post/references/hooks.json), weighted count, humanized. |
| `/x-thread` | Thread Builder | Decides single post vs long post vs thread first, scores post 1, cuts to X's weighted limit, and lints breaks and links. |
| `/x-comment` | Comment Drafter | Replies or quotes on other people's posts across nine reply types, individually or in daily engagement batches. |
| `/x-reply` | Reply Handler | Triages replies under your own posts (`LEAD`, `SUBSTANCE`, `PEER`, `QUESTION`, `SUPPORT`, `NOISE`) and drafts answers in priority order. |
| `/x-profile` | Profile Optimizer | Scores your profile out of 100 on a [12-part rubric](skills/x-profile/references/rubric.json) and rewrites bio, pinned post, and header in fix-first order. |
| `/x-plan` | Content Planner | Plans your week (formats, angles, hook formulas, 10 engage accounts) informed by X's live ranking weights and your history. |
| `/x-viral` | Virality Engine | Ranks niche posts by outlier multiple over each account's own median, breaks down hook/structure/format, and recreates the top three in your voice. |
| `/x-human` | Humanizer | Strips invisible characters, em dashes, and 176 AI slop terms, flags structural tells, and scores drafts on a five-check panel. |
| `/x-repurpose` | Repurposer | Extracts standalone claims, numbers, stories, and mechanisms from a long asset into a week of posts and one thread. |
| `/x-dm` | DM Handler | Drafts warm first messages plus +4/+10 day follow-ups, and triages pasted DM inboxes and message requests. |
| `/x-audit` | Account Audit | Reads your X analytics CSV export and ranks posts by engagement, replies, and shares per impression — with sample size `n` on every claim. |

## Companion Local PWA (powered by `agy` CLI)

Run the zero-dependency local web app (installable PWA on desktop or phone over
Tailscale/LAN) with a single command:

```bash
# Localhost only (no PIN required)
python3 app/server.py

# Phone access over Tailscale / LAN (auto-generates PIN + token)
python3 app/server.py --bind tailscale
```

The PWA provides five views backed by headless `agy -p` (`--output-format json --json-schema`
and `--output-format stream-json` SSE) plus instant offline execution of all 11
Python tools: **Today**, **Sprint Coach** (with streaming Coach Chat), **Studio**
(live lint + X Composer intent), **Follow Cleaner**, and **Voice & Audit**.
Every `agy`-powered surface (Coach Chat, Studio, Sprint Plan/Retro, and Follow Cleaner)
includes a compact inline `agy` options bar (**Model**, **Effort**, **Continue / New chat**
on Coach Chat, and a collapsible **More options** drawer for **Agent**, **Execution Mode**,
**Print Timeout**, **OS Sandbox**, and **Disable Slash Commands**) with sticky per-surface
overrides, `Reset to default` / `Save as default`, and response metadata chips
(`model · effort · duration · tokens`).

All fourteen skills include explicit negative triggers so they activate cleanly
for X tasks without colliding with each other or firing during unrelated coding
sessions.

## Shared guardrails rule

When installed as a plugin, [`rules/x-account-guardrails.md`](rules/x-account-guardrails.md)
uses `trigger: model_decision` so it activates only during X content tasks and
never consumes context in unrelated coding workflows. It enforces:

- State directory resolution (`./.x-account/` then `~/.gemini/config/x/`)
- Voice-first drafting (reads `voice.md` before writing)
- Human-posts-only (zero automated posting, replying, liking, following, or DMs)
- Read-only research (zero timeline scraping or X login handling)
- Never fabricating proof (`{{your number}}` placeholder when data is missing)
- Running `/x-human` before shipping copy

## The nine tools

Every tool runs on standard Python 3 with zero third-party packages. Seven
never touch the network; `pull.py` uses X's documented oEmbed API and
`weights.py` reads X's public ranking weights file on GitHub (with an
`--offline` fallback). Neither needs an account or API key.

```bash
python3 skills/x-post/scripts/count.py post.txt                       # X's weighted count + six lints
python3 skills/x-post/scripts/hookscore.py hooks.txt                  # score and rank first lines, name formula
python3 skills/x-thread/scripts/thread.py draft.txt --number          # cut a draft into a thread that fits
python3 skills/x-human/scripts/humanize.py draft.txt --report         # strip invisible chars, typography, slop
python3 skills/x-human/scripts/detect.py before.txt after.txt         # five-check human score panel + delta
python3 skills/x-viral/scripts/pull.py urls.txt > swipe.tsv           # user-picked URLs -> text, format, date
python3 skills/x-viral/scripts/swipe.py swipe.tsv --out ~/.gemini/config/x/swipe.md
python3 skills/x-audit/scripts/audit.py analytics.csv                 # what worked, with sample size n
python3 skills/x-plan/scripts/weights.py                              # X's published ranking weights (or --offline)
```

### Counting the way X counts

X counts weighted characters (links = 23, emoji = 2 regardless of multi-codepoint
ZWJ sequences, CJK and `…` = 2, NFC-normalized). `count.py` implements those
rules, draws the timeline preview, and with `--premium` shows where X folds a
long post behind "Show more" (~280) and flags `@mentions` placed past the fold.

### Virality by outlier multiple

Raw views mirror follower count. `swipe.py` divides each post's views by its
own account's median (from 10–15 consecutive posts per account) so a 6,000-follower
breakout outranks a 900,000-follower routine post. It classifies hooks using
[`hooks.json`](skills/x-post/references/hooks.json), compares top third vs bottom
third, and surfaces unclassified hooks so you spot new patterns early.

### Local humanization & detection

`humanize.py` removes invisible Unicode format characters (while preserving
load-bearing ZWJ inside emoji like 👨‍💻 and subdivision flags), normalizes
typography, replaces 176 stock words/phrases from [`slop.json`](skills/x-human/references/slop.json)
without touching URLs, and flags structural tells for manual rewrite.
`detect.py` scores burstiness, specificity, slop density, fingerprint, and
voice, cleanly marking short-post inapplicable checks as `n/a`.

## The honest fine print

- **No automated posting, replying, liking, following, or DMs.** X's automation
  rules prohibit unsolicited automated replies, bulk follows, and unapproved AI
  reply bots. Every skill outputs a copy-ready block that you publish manually.
- **No scraping.** `pull.py` fetches only URLs you pick yourself through X's
  documented oEmbed endpoint at 1 request/sec (capped at 100 per run) with no
  cookies or login. You read public view counts off screen.
- **`hookscore.py` is a lint, not a reach predictor.** It catches weak openers,
  greetings, labels, and vague hooks; your own `/x-audit` tells you what
  actually performs for your audience.
- **Links are left to your own data.** Default guidance suggests placing links
  in a reply, and `/x-audit` splits your real performance by format so your
  account's data decides.
- **Detection checks are local heuristics.** They run entirely locally and do
  not call GPTZero, Originality, Copyleaks, Winston, or Turnitin. Nobody can
  honestly promise "undetectable".
- **Nothing fabricates.** Missing figures come back as `{{your number}}` and
  are flagged every time.

## Repository layout

```text
x-account-skills/
├── plugin.json                              Antigravity v1 plugin manifest
├── rules/x-account-guardrails.md            Model-triggered shared X guardrails
├── skills/
│   ├── x-voice/     SKILL.md + assets/voice.md
│   ├── x-post/      SKILL.md + scripts/{count.py,hookscore.py} + references/hooks.json
│   ├── x-thread/    SKILL.md + scripts/thread.py
│   ├── x-comment/   SKILL.md
│   ├── x-reply/     SKILL.md
│   ├── x-profile/   SKILL.md + references/rubric.json
│   ├── x-plan/      SKILL.md + scripts/weights.py
│   ├── x-viral/     SKILL.md + scripts/{pull.py,swipe.py}
│   ├── x-human/     SKILL.md + scripts/{humanize.py,detect.py} + references/slop.json
│   ├── x-repurpose/ SKILL.md
│   ├── x-dm/        SKILL.md
│   └── x-audit/     SKILL.md + scripts/audit.py
└── tests/
    ├── validate_plugin.py                   Manifest, frontmatter, path & permission validator
    └── test_tools.py                        Zero-dependency unittest suite for all 9 tools
```

## Validate & test locally

```bash
python3 tests/validate_plugin.py
python3 -m unittest discover -s tests -v
# If you have the Antigravity CLI installed:
agy plugin validate --strict .
```

## Credit & Attribution

Adapted for Google Antigravity from [`Jakeschincariol/x-agent-skill`](https://github.com/Jakeschincariol/x-agent-skill)
by Jake Schincariol (MIT License). Antigravity adaptations include the native
`plugin.json` manifest, standard `scripts/` / `references/` / `assets/` skill
bundles, `/x-voice` onboarding skill, model-triggered `rules/x-account-guardrails.md`,
explicit negative triggers across all twelve skills, `~/.gemini/config/x/` and
workspace-local `./.x-account/` state resolution, and an automated validation
and test suite.

## License

MIT. See [LICENSE](LICENSE).
