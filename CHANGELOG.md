# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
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
