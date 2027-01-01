# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Security
- **Health endpoint & hook scoring hardening (`app/`)**: `GET /api/health` only runs `agy_client.check_health()` for authenticated callers (unauthenticated remote clients get `agy: {available: null, binary: null, version: null}`, so the local binary path/version are not disclosed and no `agy` subprocess is spawned); `tools_bridge.score_hook` passes `--hook=<first line>` as a single argv token so dash-prefixed drafts cannot be parsed as `hookscore.py` options. Regression tests in [`tests/test_security_hardening.py`](tests/test_security_hardening.py).
- **Companion PWA hardening (`app/`, `skills/x-clean/`)**: unauthenticated localhost mode now only answers `/api/*` requests with a loopback `Host` header (DNS-rebinding guard; use `--bind lan|tailscale` behind reverse proxies); failed PIN/token attempts are limited to 10 per client IP with a 15-minute lockout (HTTP 429) across `/api/auth/login` and `X-Coach-Token`; static-file containment uses `Path.is_relative_to`; imported `following.js` profile URLs are restricted to `https://` X/Twitter hosts (`safe_profile_url()` in `cleaner.py`, mirrored by `safeXUrl()` in `app.js`). Regression tests in [`tests/test_security_hardening.py`](tests/test_security_hardening.py).

### Fixed
- A malformed `conversation_id` emitted by `agy` mid-stream no longer aborts Coach Chat (`state.set_coach_conversation_id` now clears it instead of raising); `sync_claude_plugins.py` ignores runtime `__pycache__`/`*.pyc` files when verifying vendored plugins.

### Added
- **Expandable Per-Task Guides (`/x-coach`, `app/`)**: `skills/x-coach/references/roadmap.json` now carries a `guide` mini-playbook (`goal`, `steps`, `ready_when`, `action`, `coach_prompt`) for all 15 phase gates, 12 phase daily tasks and 2 weekly overlay tasks; `sprint.py` hydrates it (deep-copied, no SQLite schema change) onto Today tasks, sprint status, roadmap data and gate toggles. The PWA renders a shared expandable checklist on Today and Sprint Coach (Expand/Collapse all, deep-link actions, `Ask Coach` pre-fill without auto-send, DOM-builder only, `sw.js` cache `x-coach-shell-v3`).
- **Inline `agy` CLI Options Across Every Companion PWA Surface (`app/`)**:
  - Extended [`app/agy_client.py`](app/agy_client.py) with strict option validation (`normalize_options` preventing flag injection), `agy models` / `agy agents` discovery with 60s TTL caching and graceful offline fallback, full startup flags (`--model`, `--effort`, `--agent`, `--mode`, `--print-timeout`, `--sandbox`, `--disable-slash-commands`, `--conversation`), real `stream-json` (`init` / `step_update` / `result`) parsing alongside legacy formats, and response metadata capture (`duration_seconds`, `usage`, `conversation_id`).
  - Added idempotent `chat_messages.meta_json` migration in [`skills/x-coach/scripts/sprint.py`](skills/x-coach/scripts/sprint.py), sticky per-surface overrides (`coach_chat`, `studio`, `sprint_actions`, `cleaner`) and Coach Chat session state in [`app/state.py`](app/state.py), and `GET /api/agy/options`, `PUT /api/agy/surface-options`, `POST /api/coach/chat/reset`, and `DELETE /api/coach/chat` in [`app/server.py`](app/server.py).
  - Added reusable inline `agy` options bars with collapsible **More options** drawer (`Agent`, `Mode`, `Timeout`, `OS Sandbox`, `Disable slash commands`, `Reset to default`, `Save as default`), Coach Chat **Continue / New chat** controls, response metadata chips, last-run pills, and upgraded **Settings** dropdowns across [`app/static/`](app/static/) (bumped `sw.js` cache to `x-coach-shell-v2`).
  - Expanded [`tests/test_app_server.py`](tests/test_app_server.py) and updated [`docs/architecture.md`](docs/architecture.md) and [`README.md`](README.md).
- **Claude Code GitHub App Workflows & Plugin Standard (`v1.4.0`)**:
  - Vendored 8 official plugins from `anthropics/claude-plugins-official` (`code-review`, `pr-review-toolkit`, `security-guidance`, `code-simplifier`, `claude-md-management`, `feature-dev`, `commit-commands`, `frontend-design`) into `.claude/plugins/` pinned by `manifest.json` and validated by `sync_claude_plugins.py --check` in CI.
  - Added root [`CLAUDE.md`](CLAUDE.md), [`.claude/claude-security-guidance.md`](.claude/claude-security-guidance.md), and canonical [`docs/architecture.md`](docs/architecture.md) (linked from `README.md`).
  - Upgraded [`.github/workflows/claude.yml`](.github/workflows/claude.yml) and [`.github/workflows/pr-review.yml`](.github/workflows/pr-review.yml) + [`.github/workflows/prompts/pr-review.md`](.github/workflows/prompts/pr-review.md) with vendored plugin wiring, headless `security-guidance` env guards, `.claude/plugins/**/hooks/**` human-review gate (`needs-human-review`), and merge-abort idempotency guard.
  - Added scheduled [`.github/workflows/security-review.yml`](.github/workflows/security-review.yml) (Mon/Wed/Fri 06:40 UTC) with OAuth auto-remediation and weekly [`.github/workflows/update-claude-plugins.yml`](.github/workflows/update-claude-plugins.yml) (Sundays 05:40 UTC).
  - Expanded [`tests/test_claude_workflows.py`](tests/test_claude_workflows.py) and made `sync_claude_plugins.py` Python 3.10-compatible (`timezone.utc`).
- **E2E 0→10K Growth Sprint Coach (`/x-coach`), Follow Accounts Cleaner (`/x-clean`), and Local PWA (`app/`)**:
  - New standalone skill [`skills/x-clean/`](skills/x-clean/) with `scripts/cleaner.py` (hybrid `following.js` + pasted Following page ingestion, offline heuristic scorer, 4-bucket triage with protected whitelist, safe daily batch cap default 30/day, idempotent `VIP_ENGAGE` promotion to `plan.md`, and `cleaner.md` sync) and `references/rubric.json`.
  - New standalone skill [`skills/x-coach/`](skills/x-coach/) with `scripts/sprint.py` (4-phase, 26-sprint 2027 compounding S-curve roadmap, phase-gate checklists, daily 30–45m tasks, streak/pace tracking, `sprint.md` sync) and built-in `quant-ai-cs-math` starter preset.
  - Zero-dependency local-first PWA under [`app/`](app/) (`server.py`, `state.py`, `agy_client.py`, `tools_bridge.py`, and responsive 5-tab vanilla HTML/CSS/JS frontend) supporting headless `agy -p` structured JSON and streaming SSE, offline tool execution, and PIN/token-gated Tailscale/LAN remote access.
  - Expanded validation and test coverage in [`tests/validate_plugin.py`](tests/validate_plugin.py), [`tests/test_coach_and_clean.py`](tests/test_coach_and_clean.py), and [`tests/test_app_server.py`](tests/test_app_server.py).
- **Claude Code GitHub App Workflows (`v1.3.0` Standard)**:
  - Interactive `@claude` workflow [`.github/workflows/claude.yml`](.github/workflows/claude.yml) using floating latest Sonnet High + Opus Advisor (`--model sonnet --effort high --advisor opus`, `settings: '{"advisorModel": "opus"}'`), `actions/checkout@v7` for SHA-256 repository compatibility, and graceful skip when `CLAUDE_CODE_OAUTH_TOKEN` is absent.
  - Automated PR review, auto-fix, and auto-merge workflow [`.github/workflows/pr-review.yml`](.github/workflows/pr-review.yml) + [`.github/workflows/prompts/pr-review.md`](.github/workflows/prompts/pr-review.md) polling `Validate & Test` on the exact `CURRENT_SHA`, enforcing headless CI hardening (`--permission-mode default`, `--disallowedTools "Agent,Task"`, synchronous foreground execution, fail-fast missing-verdict guard), round-cap escalation (`ROUND_CAP: 3`), and zero-token `[skip pr-review]` fast-path recovery.
  - Zero-dependency `unittest` workflow contract suite in [`tests/test_claude_workflows.py`](tests/test_claude_workflows.py).

## [1.0.0] - 2026-12-06

### Added
- Initial Antigravity-native X account skills plugin (`plugin.json`), shared guardrail rule (`rules/x-account-guardrails.md`), 12 `/x-*` skills, 9 zero-dependency Python 3 tools, and automated plugin validation & unittest suite.
