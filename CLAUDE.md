# CLAUDE.md — `x-account-skills`

Canonical repository instructions for Claude Code (interactive `@claude`, `PR Review`, and scheduled `Security Review`).

## Purpose & Architecture

`AntaresAndBharani/x-account-skills` bundles:
- **14 Google Antigravity skills** (`skills/x-*/SKILL.md`) plus **1 model-triggered guardrail rule** (`rules/x-account-guardrails.md`) packaged via `plugin.json`.
- **11 zero-dependency Python 3.10+ stdlib CLI tools** (`skills/*/scripts/*.py`).
- **Companion Local PWA (`app/`)**: zero-dependency Python HTTP/SSE server (`app/server.py`, `app/agy_client.py`, `app/state.py`, `app/tools_bridge.py`) and vanilla HTML/CSS/JS frontend (`app/static/`), backed by headless `agy` CLI and SQLite (`$X_STATE/coach.db`).
- **System & automation map:** [`docs/architecture.md`](docs/architecture.md).

## Verification Commands

Run all three synchronously before finishing any code or workflow change:

```bash
python3 tests/validate_plugin.py
python3 .github/workflows/scripts/sync_claude_plugins.py --check
python3 -m unittest discover -s tests -v
```

## Non-Negotiable Invariants

1. **Zero third-party Python dependencies:** All tools, `app/`, workflow scripts, and tests MUST run on Python 3.10+ standard library only (avoid Python 3.11+-only APIs such as `datetime.UTC`; use `datetime.timezone.utc`).
2. **Human-posts-only X guardrails:** Zero automated posting, replying, liking, reposting, following, or DMs. Zero timeline scraping, X login handling, or cookie handling. Never fabricate metrics (`{{your number}}` placeholder).
3. **Antigravity plugin purity:** Never put Claude-specific paths (`~/.claude`, `.claude-plugin`, `.claude/skills`) inside `plugin.json`, `rules/`, or `skills/` (enforced by `tests/validate_plugin.py`).
4. **Git SHA-256 repository:** Every GitHub Actions workflow MUST use `actions/checkout@v7` and `actions/setup-python@v7` (never `@v4`/`@v5`).
5. **Vendored Claude plugins:** `.claude/plugins/` is pinned via `.claude/plugins/manifest.json` and checksum-verified by `sync_claude_plugins.py --check`. Do **not** manually edit files under `.claude/plugins/`.
6. **Architecture diagram freshness:** Update `docs/architecture.md` in the same PR whenever runtime systems, API endpoints, SQLite schema, external APIs, or CI/automation workflows change.
7. **Secrets by name only:** Reference `CLAUDE_CODE_OAUTH_TOKEN` and `ORCHESTRATION_PAT` by name only; never commit secret values or machine-specific local paths.
