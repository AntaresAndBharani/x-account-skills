# Architecture & Infrastructure — `x-account-skills`

> Canonical system, runtime, and delivery infrastructure map for `AntaresAndBharani/x-account-skills`. Maintained under the organization's architecture diagram standard.

## Overview

`x-account-skills` packages:
1. **Google Antigravity Plugin (`plugin.json`):** 14 `/x-*` Agent Skills (`skills/x-*/SKILL.md`), 1 model-triggered guardrail rule (`rules/x-account-guardrails.md`), and 11 zero-dependency Python 3.10+ stdlib CLI tools (`skills/*/scripts/*.py`).
2. **Companion Local PWA (`app/`):** A zero-dependency Python HTTP/SSE server (`app/server.py`, `app/state.py`, `app/tools_bridge.py`, `app/agy_client.py`) and vanilla HTML/CSS/JS Progressive Web App (`app/static/`) backed by headless `agy` CLI and SQLite (`$X_STATE/coach.db`).
3. **CI & Automated Governance (`.github/workflows/`, `.claude/plugins/`):** Python 3.10/3.12 CI validation plus the standardized **v1.4.0 Claude Code Review & Plugin Suite** (`claude.yml`, `pr-review.yml`, `security-review.yml`, `update-claude-plugins.yml`).

---

## View 1 — Runtime & Local Infrastructure

```mermaid
flowchart LR
    subgraph UserClients["User Surfaces"]
        AGYClient["Antigravity App / IDE / CLI (14 /x-* Skills)"]
        BrowserPWA["Browser / Phone PWA (app/static/)"]
    end

    subgraph LocalServer["Companion Local PWA Server (app/)"]
        Server["HTTP/SSE Server (app/server.py)"]
        StateCoord["State Coordinator (app/state.py)"]
        ToolsBridge["Tools Bridge (app/tools_bridge.py)"]
        AgyClient["agy CLI Wrapper (app/agy_client.py)"]
    end

    subgraph LocalStorage["Local State ($X_STATE)"]
        Markdown["Markdown Files (voice, plan, log, swipe, sprint, cleaner)"]
        SQLite["SQLite (coach.db)"]
    end

    subgraph ExternalLocal["Local & Public External Systems"]
        AgyCLI["Local agy CLI (headless -p json / stream-json)"]
        XOEmbed["X Public oEmbed API (publish.twitter.com)"]
        GitHubWeights["GitHub Public Ranking Weights"]
    end

    AGYClient -->|"loads skills & rules"| ToolsBridge
    AGYClient -->|"reads/writes"| Markdown
    BrowserPWA -->|"REST + SSE + PIN/Cookie Auth"| Server
    Server --> StateCoord
    Server --> ToolsBridge
    Server --> AgyClient
    StateCoord -->|"reads/writes"| Markdown
    StateCoord -->|"parameterized SQL"| SQLite
    AgyClient -->|"subprocess argv (shell=False)"| AgyCLI
    ToolsBridge -->|"count, hookscore, humanize, detect, thread, audit"| Markdown
    AGYClient -.->|"pull.py (1 req/s, no cookies)"| XOEmbed
    AGYClient -.->|"weights.py (--offline fallback)"| GitHubWeights
```

### System & Infrastructure Inventory

| System | Hosting / Provider | Auth / Secret Names | Guardrails / Notes | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **Antigravity Plugin (`plugin.json`)** | Local / Remote Agents (`agy plugin install`) | None | Validated by `tests/validate_plugin.py`; zero Claude path leaks inside `plugin.json`, `rules/`, `skills/` | Delivers 14 `/x-*` skills and `rules/x-account-guardrails.md` |
| **Companion Local PWA (`app/server.py`)** | Localhost (`127.0.0.1:8765`) or opt-in LAN/Tailscale | Auto-generated PIN / token (`X-Coach-Token`, `HttpOnly; SameSite=Strict` cookie) on non-loopback binds, with per-client-IP lockout after 10 failed PIN/token attempts (15 min, HTTP 429) | Pure Python stdlib; `hmac.compare_digest`, `Origin` CSRF guard, loopback-only `Host` allow-list on unauthenticated localhost binds (DNS-rebinding guard), CSP/nosniff/DENY headers, `https://x.com` profile-link allow-list, `sw.js` skips `/api/*` | Serves mobile-friendly web UI and REST/SSE APIs |
| **Local `agy` CLI (`app/agy_client.py`)** | User's local machine (`PATH`) | Cached local `agy` authentication | Subprocess argv list only (`shell=False`); strict option validation (`model`, `effort`, `agent`, `mode`, `timeout`, `conversation_id`); 60s TTL capability cache (`agy models`, `agy agents`); graceful offline fallback (`HTTP 503` when missing) | Powers Coach Chat streaming, Studio drafting, Sprint Plan/Retro, and Follow Cleaner AI classification with per-surface CLI options |
| **State Files & SQLite (`$X_STATE`)** | `./.x-account/` or `~/.gemini/config/x/` | None (local filesystem) | `ALLOWED_STATE_FILES` whitelist; parameterized SQLite queries; human-posts-only | Persists voice/plan/sprint/log/swipe/cleaner markdown and `coach.db` tables (`meta` incl. `agy_surface_*`/`agy_conversation_id`, `sprints`, `phase_gates`, `daily_tasks`, `follower_snapshots`, `drafts`, `audit_runs`, `chat_messages` incl. `meta_json`) |
| **X Public oEmbed & Ranking Weights** | `publish.twitter.com`, `raw.githubusercontent.com` | None (public read-only) | `pull.py` rate-limited to 1 req/s (cap 100, no login/cookies); `weights.py` supports `--offline` | Read-only outlier swipe curation and public ranking weight inspection |

### Functionality → System Call Matrix

| Functionality / User Flow | Entry Point | Target System | When Called / Trigger | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **Health & Dashboard Load** | `GET /api/health`, `GET /api/dashboard` (`app/server.py`) | `agy_client.check_health()`, `state.get_dashboard()`, SQLite | App boot / Today tab refresh | Reports `agy` readiness (binary path/version withheld and no `agy` probe for unauthenticated remote clients), active sprint, S-curve pace, streak, cleaner summary, and settings Task/gate rows (`today_tasks`, `phase_gates`, `/api/today/toggle`, `/api/sprints/gate`) carry a read-only `guide` mini-playbook hydrated by `sprint.py` from `skills/x-coach/references/roadmap.json` (no SQLite schema change) |
| **`agy` Capability Discovery & Sticky Overrides** | `GET /api/agy/options`, `PUT /api/agy/surface-options` (`app/server.py`) | `agy_client.discover_capabilities()`, SQLite `meta` | App boot, Settings refresh, or inline `agy` bar change | Discovers models/agents (`agy models`, `agy agents`) and stores sticky per-surface overrides (`coach_chat`, `studio`, `sprint_actions`, `cleaner`) with reset & save-as-default |
| **Coach Chat Streaming & Session Reset** | `POST /api/coach/chat`, `POST /api/coach/chat/reset`, `DELETE /api/coach/chat` | `agy_client.stream_prompt()`, SQLite `chat_messages` (`meta_json`) | User submits message or clicks `New chat` in Sprint Coach | Streams SSE deltas (`init`/`delta`/`done`) with `--conversation` continuation, stores response metadata chips, and resets sessions cleanly |
| **Studio Drafting & Live Lint** | `POST /api/studio/draft`, `POST /api/studio/lint` | `agy_client.stream_prompt()`, `tools_bridge.lint_draft()` | User drafts with `agy` or types in editor | Streams draft text with studio `agy` options + last-run metadata pill, and runs instant offline lint checks |
| **Sprint Plan / Retro Generation** | `POST /api/sprints/generate`, `POST /api/sprints/retro` | `agy_client.run_structured()`, `sprint.py` | User triggers plan/retro generation | Runs structured JSON (`--json-schema`) generation with `sprint_actions` options and persists markdown in `sprints` / `sprint.md` |
| **Follow Cleaner Import & Triage** | `POST /api/cleaner/{import-archive,import-paste,classify,action,promote-vip}` | `cleaner.py` SQLite, `agy_client.run_structured()` | User imports `following.js`/paste or runs triage | Triages follows with protected whitelist and 30/day cap; AI mode uses `cleaner` options (defaulting effort to `agy_triage_effort` / `low`) |
| **Voice, State Files & Audit CSV** | `GET/PUT /api/state/file`, `POST /api/audit/upload`, `GET/PUT /api/settings` | `$X_STATE/*.md`, `tools_bridge.run_audit_csv()`, SQLite `meta` | User edits files, uploads X CSV, or saves settings | Shares state contract with `/x-*` skills and stores validated global `agy_*` defaults |

---

## View 2 — Delivery & Dev/AI Automation Infrastructure

```mermaid
flowchart LR
    subgraph Triggers["GitHub Triggers"]
        PushPR["Push / Pull Request (main)"]
        Mention["@claude Mention (Issues / PRs)"]
        CronPlugins["Weekly Cron (Sun 05:40 UTC)"]
        CronSec["Scheduled Cron (Mon/Wed/Fri 06:40 UTC)"]
    end

    subgraph GHActions["GitHub Actions (SHA-256 Repo — @v7 Actions)"]
        CI["ci.yml (Validate & Test: Py 3.10 & 3.12)"]
        PRRev["pr-review.yml (PR Review: Sonnet High + Opus Advisor)"]
        ClaudeWF["claude.yml (Claude Code: @claude assistant)"]
        SecWF["security-review.yml (Security Review: Opus Medium)"]
        UpdWF["update-claude-plugins.yml (Update Claude Plugins)"]
    end

    subgraph Vendored["Vendored Official Marketplace (.claude/plugins/)"]
        Plugins["8 Official Plugins (code-review, pr-review-toolkit, security-guidance, code-simplifier, claude-md-management, feature-dev, commit-commands, frontend-design)"]
    end

    subgraph External["External Services"]
        Anthropic["Anthropic Claude API (claude-code-action@v1)"]
        Upstream["anthropics/claude-plugins-official"]
    end

    PushPR --> CI
    PushPR --> PRRev
    Mention --> ClaudeWF
    CronPlugins --> UpdWF
    CronSec --> SecWF
    PRRev -->|"loads subset + headless guards"| Plugins
    ClaudeWF -->|"loads all 8 + headless guards"| Plugins
    SecWF -->|"loads security-guidance + headless guards"| Plugins
    PRRev --> Anthropic
    ClaudeWF --> Anthropic
    SecWF --> Anthropic
    UpdWF -->|"sync_claude_plugins.py"| Upstream
```

### Automation & Pipeline Matrix

| Workflow / Script | Trigger / Schedule | External Systems Called | Purpose |
| :--- | :--- | :--- | :--- |
| `.github/workflows/ci.yml` (`Validate & Test`) | `push` (`main`), `pull_request` | GitHub Actions (`ubuntu-latest`, Python 3.10 & 3.12) | Runs `tests/validate_plugin.py`, `sync_claude_plugins.py --check`, and `python3 -m unittest discover -s tests -v` |
| `.github/workflows/claude.yml` (`Claude Code`) | `issue_comment`, `pull_request_review_comment`, `issues`, `pull_request_review` (`@claude`) | `anthropics/claude-code-action@v1` (`CLAUDE_CODE_OAUTH_TOKEN`), vendored `.claude/plugins/` (8 plugins) | Interactive `@claude` assistant (floating `sonnet` High + `opus` Advisor, headless `security-guidance` env guards) |
| `.github/workflows/pr-review.yml` + `prompts/pr-review.md` (`PR Review`) | `pull_request` (`main`, non-draft), `workflow_dispatch` | `anthropics/claude-code-action@v1` (`CLAUDE_CODE_OAUTH_TOKEN`, `ORCHESTRATION_PAT`), vendored `.claude/plugins/` (5 plugins) | Automated PR review (3-round cap), `.claude/plugins/**/hooks/**` gate + `needs-human-review`, `[skip pr-review]` auto-fix fast-path, merge-abort idempotency guard, `Validate & Test` exact-SHA CI poll, squash-merge, parent-story closure |
| `.github/workflows/security-review.yml` + `prompts/security-review.md` + `scripts/security_review_publish.py` (`Security Review`) | `schedule` (`40 6 * * 1,3,5`), `workflow_dispatch` (`dry_run`, `open_as_draft`) | `anthropics/claude-code-action@v1` (`CLAUDE_CODE_OAUTH_TOKEN`, `ORCHESTRATION_PAT`), `security-guidance` plugin | Scheduled Opus Medium security audit with OAuth auto-remediation, rolling `security/automated-audit` PR, and deduplicated manual-action issues |
| `.github/workflows/update-claude-plugins.yml` + `scripts/sync_claude_plugins.py` (`Update Claude Plugins`) | `schedule` (`40 5 * * 0`), `workflow_dispatch` (`dry_run`, `target_ref`) | GitHub (`anthropics/claude-plugins-official`), `ORCHESTRATION_PAT` / `GITHUB_TOKEN` | Deterministic weekly sync of vendored plugins under `.claude/plugins/`, checksum validation, and rolling `chore/update-claude-plugins` PR (`needs-human-review` when executable hooks change) |
