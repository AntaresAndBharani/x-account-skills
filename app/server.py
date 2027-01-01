#!/usr/bin/env python3
"""
server.py - zero-dependency local-first PWA server for x-account-skills.

Usage:
    python3 app/server.py                          # localhost:8765 (no PIN needed)
    python3 app/server.py --bind tailscale         # LAN/Tailscale bind with auto-PIN/token
    python3 app/server.py --bind lan --pin 123456  # custom PIN for phone PWA access

Pure Python 3 standard library (`http.server`, `sqlite3`, `hmac`, `secrets`).
"""

from __future__ import annotations

import argparse
import hmac
import http.cookies
import ipaddress
import json
import mimetypes
import re
import secrets
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app import agy_client, state, tools_bridge  # noqa: E402

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_BODY_BYTES = 10 * 1024 * 1024  # 10 MB
COOKIE_NAME = "x_coach_session"
MAX_AUTH_FAILURES = 10  # failed PIN/token attempts per client IP before lockout
AUTH_LOCKOUT_SECONDS = 15 * 60


def _is_loopback_host(host: str) -> bool:
    if host in ("localhost", "127.0.0.1", "::1"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _host_header_hostname(host_hdr: str) -> str:
    """Return the lower-cased hostname portion of an HTTP `Host` header (port stripped)."""
    h = (host_hdr or "").strip().lower()
    if h.startswith("["):
        end = h.find("]")
        return h[1:end] if end != -1 else ""
    if h.count(":") == 1:
        h = h.split(":", 1)[0]
    return h


def _resolve_bind_host(bind: str | None, host: str | None) -> str:
    if host:
        return host
    if bind == "lan":
        return "0.0.0.0"
    if bind == "tailscale":
        return "0.0.0.0"
    return "127.0.0.1"


def _send_security_headers(handler: BaseHTTPRequestHandler) -> None:
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("X-Frame-Options", "DENY")
    handler.send_header("Referrer-Policy", "same-origin")
    handler.send_header(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'",
    )


class CoachServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        state_dir: Path,
        *,
        require_auth: bool = False,
        auth_pin: str | None = None,
        auth_token: str | None = None,
    ) -> None:
        self.state_dir = state_dir.resolve()
        self.require_auth = require_auth
        self.auth_pin = auth_pin or f"{secrets.randbelow(900000) + 100000}"
        self.auth_token = auth_token or secrets.token_urlsafe(24)
        self.sessions: set[str] = set()
        self._auth_failures: dict[str, list[float]] = {}
        self._auth_lock = threading.Lock()
        state.ensure_ready(self.state_dir)
        super().__init__(server_address, CoachRequestHandler)

    def auth_locked_out(self, client: str) -> bool:
        now = time.monotonic()
        with self._auth_lock:
            recent = [t for t in self._auth_failures.get(client, []) if now - t < AUTH_LOCKOUT_SECONDS]
            if recent:
                self._auth_failures[client] = recent
            else:
                self._auth_failures.pop(client, None)
            return len(recent) >= MAX_AUTH_FAILURES

    def record_auth_failure(self, client: str) -> None:
        with self._auth_lock:
            self._auth_failures.setdefault(client, []).append(time.monotonic())

    def clear_auth_failures(self, client: str) -> None:
        with self._auth_lock:
            self._auth_failures.pop(client, None)


class CoachRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: CoachServer

    def log_message(self, format: str, *args: Any) -> None:
        # Keep stdout clean during tests; print concise logs to stderr.
        sys.stderr.write(f"[x-coach] {self.address_string()} - {format % args}\n")

    def _json(self, payload: Any, status: int = 200, extra_headers: dict[str, str] | None = None) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        _send_security_headers(self)
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _error(self, message: str, status: int = 400) -> None:
        self._json({"error": message}, status=status)

    def _read_json(self) -> dict[str, Any]:
        raw_len = self.headers.get("Content-Length")
        if not raw_len:
            return {}
        try:
            length = int(raw_len)
        except ValueError:
            raise ValueError("Invalid Content-Length header")
        if length < 0 or length > MAX_BODY_BYTES:
            raise ValueError("Request body exceeds 10 MB limit")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def _is_authenticated(self) -> bool:
        if not self.server.require_auth:
            return True
        token_hdr = self.headers.get("X-Coach-Token", "")
        client = self.client_address[0]
        if token_hdr and not self.server.auth_locked_out(client):
            if hmac.compare_digest(token_hdr, self.server.auth_token) or hmac.compare_digest(
                token_hdr, self.server.auth_pin
            ):
                return True
            self.server.record_auth_failure(client)
        cookie_hdr = self.headers.get("Cookie", "")
        if cookie_hdr:
            c = http.cookies.SimpleCookie()
            try:
                c.load(cookie_hdr)
                if COOKIE_NAME in c and c[COOKIE_NAME].value in self.server.sessions:
                    return True
            except http.cookies.CookieError:
                pass
        return False

    def _csrf_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        parsed_origin = urlparse(origin)
        host_hdr = self.headers.get("Host", "")
        if not parsed_origin.netloc:
            return False
        return parsed_origin.netloc.lower() == host_hdr.lower()

    def _sse_start(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        _send_security_headers(self)
        self.end_headers()

    def _sse_send(self, event: str, data: Any) -> bool:
        try:
            payload = f"event: {event}\ndata: {json.dumps(data)}\n\n".encode("utf-8")
            self.wfile.write(payload)
            self.wfile.flush()
            return True
        except (BrokenPipeError, ConnectionResetError):
            return False

    def _serve_static(self, rel_path: str) -> None:
        if not rel_path or rel_path == "/":
            rel_path = "/index.html"
        target = (STATIC_DIR / rel_path.lstrip("/")).resolve()
        if not target.is_relative_to(STATIC_DIR.resolve()) or not target.is_file():
            target = STATIC_DIR / "index.html"
            if not target.is_file():
                self._error("Not found", 404)
                return
        mime, _ = mimetypes.guess_type(str(target))
        if target.suffix == ".js":
            mime = "application/javascript; charset=utf-8"
        elif target.suffix == ".json":
            mime = "application/json; charset=utf-8"
        elif target.suffix == ".css":
            mime = "text/css; charset=utf-8"
        elif target.suffix == ".svg":
            mime = "image/svg+xml"
        elif target.suffix == ".html":
            mime = "text/html; charset=utf-8"
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache" if target.suffix in (".html", ".js") else "public, max-age=300")
        _send_security_headers(self)
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self) -> bool:
        """Block DNS-rebinding: unauthenticated loopback mode only answers loopback Host headers."""
        if self.server.require_auth:
            return True
        hostname = _host_header_hostname(self.headers.get("Host", ""))
        return bool(hostname) and _is_loopback_host(hostname)

    def _check_api_guards(self, path: str, *, mutating: bool = False) -> bool:
        if not self._host_ok():
            self._error("Host header not allowed", HTTPStatus.FORBIDDEN)
            return False
        if mutating and not self._csrf_ok():
            self._error("CSRF origin mismatch", HTTPStatus.FORBIDDEN)
            return False
        if path in ("/api/health", "/api/auth/login", "/api/auth/logout"):
            return True
        if not self._is_authenticated():
            self._error("Authentication required", HTTPStatus.UNAUTHORIZED)
            return False
        return True

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if not path.startswith("/api/"):
            self._serve_static(path)
            return

        if not self._check_api_guards(path, mutating=False):
            return

        try:
            if path == "/api/health":
                authenticated = self._is_authenticated()
                # Unauthenticated remote clients must not learn local filesystem paths
                # (agy binary location), CLI versions/errors, or trigger subprocess spawns.
                agy_health = (
                    agy_client.check_health()
                    if authenticated
                    else {"available": None, "binary": None, "version": None, "message": "authentication required"}
                )
                self._json(
                    {
                        "ok": True,
                        "require_auth": self.server.require_auth,
                        "authenticated": authenticated,
                        "agy": agy_health,
                    }
                )
                return

            if path == "/api/dashboard":
                self._json(state.get_dashboard(self.server.state_dir))
                return

            if path == "/api/sprints":
                self._json(state.sprint_mod.list_roadmap_data(self.server.state_dir))
                return

            if path == "/api/agy/options":
                refresh = qs.get("refresh", ["0"])[0] in ("1", "true", "yes")
                self._json(
                    {
                        "health": agy_client.check_health(),
                        "capabilities": agy_client.discover_capabilities(force_refresh=refresh),
                        "defaults": state.get_settings(self.server.state_dir),
                        "surface_overrides": state.get_surface_overrides(self.server.state_dir),
                        "coach_conversation_id": state.get_coach_conversation_id(self.server.state_dir),
                    }
                )
                return

            if path == "/api/coach/chat":
                self._json(
                    {
                        "messages": state.get_chat_history(self.server.state_dir),
                        "coach_conversation_id": state.get_coach_conversation_id(self.server.state_dir),
                    }
                )
                return

            if path == "/api/drafts":
                self._json({"drafts": state.list_drafts(self.server.state_dir)})
                return

            if path == "/api/cleaner/accounts":
                bucket = qs.get("bucket", [None])[0]
                status = qs.get("status", [None])[0]
                search = qs.get("search", [None])[0]
                limit = min(500, int(qs.get("limit", ["200"])[0]))
                offset = max(0, int(qs.get("offset", ["0"])[0]))
                listing = state.cleaner_mod.list_accounts(
                    self.server.state_dir,
                    bucket=bucket,
                    status=status,
                    search=search,
                    limit=limit,
                    offset=offset,
                )
                summary = state.cleaner_mod.get_summary(self.server.state_dir)
                batch = state.cleaner_mod.get_daily_batch(self.server.state_dir)
                self._json({**listing, "summary": summary, "daily_batch": batch})
                return

            if path == "/api/state/files":
                self._json({"files": state.list_state_files(self.server.state_dir)})
                return

            if path == "/api/state/file":
                filename = qs.get("name", [""])[0]
                content = state.read_state_file(self.server.state_dir, filename)
                self._json({"filename": filename, "content": content})
                return

            if path == "/api/audit/latest":
                self._json({"audit": state.get_latest_audit(self.server.state_dir)})
                return

            if path == "/api/weights":
                self._json(tools_bridge.get_ranking_weights(offline=True))
                return

            if path == "/api/settings":
                self._json(
                    {
                        **state.get_settings(self.server.state_dir),
                        "agy": agy_client.check_health(),
                        "require_auth": self.server.require_auth,
                    }
                )
                return

            self._error("Not found", 404)
        except ValueError as exc:
            self._error(str(exc), 400)
        except KeyError as exc:
            self._error(str(exc), 404)
        except Exception as exc:
            self._error(str(exc), 500)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if not self._check_api_guards(path, mutating=True):
            return

        try:
            body = self._read_json()

            if path == "/api/auth/login":
                client = self.client_address[0]
                if self.server.auth_locked_out(client):
                    self._error("Too many failed attempts; try again later", HTTPStatus.TOO_MANY_REQUESTS)
                    return
                secret = str(body.get("pin") or body.get("token") or "")
                if secret and (
                    hmac.compare_digest(secret, self.server.auth_pin)
                    or hmac.compare_digest(secret, self.server.auth_token)
                ):
                    self.server.clear_auth_failures(client)
                    sid = secrets.token_urlsafe(24)
                    self.server.sessions.add(sid)
                    cookie = f"{COOKIE_NAME}={sid}; Path=/; HttpOnly; SameSite=Strict"
                    self._json({"ok": True}, extra_headers={"Set-Cookie": cookie})
                else:
                    self.server.record_auth_failure(client)
                    self._error("Invalid PIN or token", HTTPStatus.UNAUTHORIZED)
                return

            if path == "/api/auth/logout":
                cookie_hdr = self.headers.get("Cookie", "")
                if cookie_hdr:
                    c = http.cookies.SimpleCookie()
                    c.load(cookie_hdr)
                    if COOKIE_NAME in c:
                        self.server.sessions.discard(c[COOKIE_NAME].value)
                clear = f"{COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"
                self._json({"ok": True}, extra_headers={"Set-Cookie": clear})
                return

            if path == "/api/today/toggle":
                task_key = str(body.get("task_key") or "").strip()
                done = body.get("done")
                tasks = state.sprint_mod.toggle_daily_task(
                    self.server.state_dir,
                    task_key,
                    done=bool(done) if isinstance(done, bool) else None,
                )
                self._json(
                    {
                        "tasks": tasks,
                        "streak": state.sprint_mod.compute_streak(self.server.state_dir),
                    }
                )
                return

            if path == "/api/followers":
                followers = int(body["followers"])
                following = int(body["following"]) if body.get("following") not in (None, "") else None
                notes = str(body.get("notes") or "")
                snap = state.sprint_mod.log_followers(
                    self.server.state_dir, followers, following=following, notes=notes
                )
                pace = state.sprint_mod.compute_pace(self.server.state_dir)
                self._json({"snapshot": snap, "pace": pace})
                return

            if path == "/api/sprints/gate":
                gate_key = str(body.get("gate_key") or "").strip()
                done = body.get("done")
                gate = state.sprint_mod.toggle_gate(
                    self.server.state_dir,
                    gate_key,
                    done=bool(done) if isinstance(done, bool) else None,
                )
                self._json({"gate": gate})
                return

            if path == "/api/sprints/advance":
                force = bool(body.get("force", False))
                self._json(state.sprint_mod.advance_sprint(self.server.state_dir, force=force))
                return

            if path == "/api/sprints/generate":
                active = state.sprint_mod.get_active_sprint(self.server.state_dir)
                audit = state.get_latest_audit(self.server.state_dir)
                eff = state.resolve_effective_agy_options(
                    self.server.state_dir, "sprint_actions", body.get("agy_options")
                )
                prompt = agy_client.build_sprint_plan_prompt(
                    voice_md=state.read_state_file(self.server.state_dir, "voice.md"),
                    sprint_md=state.read_state_file(self.server.state_dir, "sprint.md"),
                    cleaner_md=state.read_state_file(self.server.state_dir, "cleaner.md"),
                    audit_summary=json.dumps(audit["report"]) if audit else "No audit uploaded yet.",
                )
                agy_meta: dict[str, Any] = {}
                result = agy_client.run_structured(
                    prompt,
                    agy_client.SPRINT_TEXT_SCHEMA,
                    cwd=REPO_ROOT,
                    model=eff["model"] or None,
                    effort=eff["effort"] or None,
                    agent=eff["agent"] or None,
                    mode=eff["mode"] or None,
                    print_timeout=eff["timeout"] or None,
                    sandbox=eff["sandbox"],
                    disable_slash_commands=eff["disable_slash_commands"],
                    meta_out=agy_meta,
                )
                md = result.get("markdown") if isinstance(result, dict) else str(result)
                updated = state.sprint_mod.update_sprint_text(
                    self.server.state_dir, active["number"], plan_md=md
                )
                self._json({"sprint": updated, "generated": result, "agy_meta": agy_meta})
                return

            if path == "/api/sprints/retro":
                active = state.sprint_mod.get_active_sprint(self.server.state_dir)
                audit = state.get_latest_audit(self.server.state_dir)
                eff = state.resolve_effective_agy_options(
                    self.server.state_dir, "sprint_actions", body.get("agy_options")
                )
                prompt = agy_client.build_retro_prompt(
                    voice_md=state.read_state_file(self.server.state_dir, "voice.md"),
                    sprint_md=state.read_state_file(self.server.state_dir, "sprint.md"),
                    cleaner_md=state.read_state_file(self.server.state_dir, "cleaner.md"),
                    audit_summary=json.dumps(audit["report"]) if audit else "No audit uploaded yet.",
                )
                agy_meta = {}
                result = agy_client.run_structured(
                    prompt,
                    agy_client.SPRINT_TEXT_SCHEMA,
                    cwd=REPO_ROOT,
                    model=eff["model"] or None,
                    effort=eff["effort"] or None,
                    agent=eff["agent"] or None,
                    mode=eff["mode"] or None,
                    print_timeout=eff["timeout"] or None,
                    sandbox=eff["sandbox"],
                    disable_slash_commands=eff["disable_slash_commands"],
                    meta_out=agy_meta,
                )
                md = result.get("markdown") if isinstance(result, dict) else str(result)
                updated = state.sprint_mod.update_sprint_text(
                    self.server.state_dir, active["number"], retro_md=md
                )
                self._json({"sprint": updated, "generated": result, "agy_meta": agy_meta})
                return

            if path == "/api/coach/chat/reset":
                clear_history = bool(body.get("clear_history", False))
                self._json(state.reset_coach_chat(self.server.state_dir, clear_history=clear_history))
                return

            if path == "/api/coach/chat":
                message = str(body.get("message") or "").strip()
                if not message:
                    self._error("Message is required", 400)
                    return
                history = state.get_chat_history(self.server.state_dir)
                eff = state.resolve_effective_agy_options(
                    self.server.state_dir, "coach_chat", body.get("agy_options")
                )
                continue_session = bool(eff.get("continue_session", True))
                conv_id = state.get_coach_conversation_id(self.server.state_dir) if continue_session else ""
                state.append_chat_message(self.server.state_dir, "user", message)
                prompt = agy_client.build_coach_prompt(
                    message,
                    voice_md=state.read_state_file(self.server.state_dir, "voice.md"),
                    sprint_md=state.read_state_file(self.server.state_dir, "sprint.md"),
                    cleaner_md=state.read_state_file(self.server.state_dir, "cleaner.md"),
                    plan_md=state.read_state_file(self.server.state_dir, "plan.md"),
                    history=history,
                )
                self._sse_start()
                chunks: list[str] = []
                for ev in agy_client.stream_prompt(
                    prompt,
                    cwd=REPO_ROOT,
                    model=eff["model"] or None,
                    effort=eff["effort"] or None,
                    agent=eff["agent"] or None,
                    mode=eff["mode"] or None,
                    print_timeout=eff["timeout"] or None,
                    sandbox=eff["sandbox"],
                    disable_slash_commands=eff["disable_slash_commands"],
                    conversation_id=conv_id or None,
                ):
                    if ev["type"] == "init":
                        new_conv = ev.get("conversation_id") or ""
                        if new_conv and continue_session:
                            state.set_coach_conversation_id(self.server.state_dir, new_conv)
                        continue
                    if ev["type"] == "delta":
                        chunks.append(ev["text"])
                        if not self._sse_send("delta", {"text": ev["text"]}):
                            return
                    elif ev["type"] == "error":
                        self._sse_send("error", {"error": ev["error"]})
                        return
                    elif ev["type"] == "done":
                        full = "".join(chunks) or ev.get("text", "")
                        meta = ev.get("meta") if isinstance(ev.get("meta"), dict) else {}
                        if not meta:
                            meta = {
                                k: v
                                for k, v in (
                                    ("model", eff["model"]),
                                    ("effort", eff["effort"]),
                                    ("agent", eff["agent"]),
                                    ("mode", eff["mode"]),
                                )
                                if v
                            }
                        done_conv = meta.get("conversation_id") or ev.get("conversation_id") or ""
                        if done_conv and continue_session:
                            state.set_coach_conversation_id(self.server.state_dir, done_conv)
                        if full:
                            state.append_chat_message(self.server.state_dir, "assistant", full, meta=meta)
                        self._sse_send("done", {"text": full, "meta": meta})
                        return
                return

            if path == "/api/studio/lint":
                text = str(body.get("text") or "")
                mode = str(body.get("mode") or "post")
                premium = bool(body.get("premium", True))
                self._json(tools_bridge.lint_draft(text, premium=premium, mode=mode))
                return

            if path == "/api/studio/draft":
                mode = str(body.get("mode") or "post")
                brief = str(body.get("brief") or "").strip()
                if not brief:
                    self._error("Brief is required", 400)
                    return
                eff = state.resolve_effective_agy_options(
                    self.server.state_dir, "studio", body.get("agy_options")
                )
                prompt = agy_client.build_draft_prompt(
                    mode,
                    brief,
                    voice_md=state.read_state_file(self.server.state_dir, "voice.md"),
                    sprint_md=state.read_state_file(self.server.state_dir, "sprint.md"),
                    plan_md=state.read_state_file(self.server.state_dir, "plan.md"),
                )
                self._sse_start()
                chunks = []
                for ev in agy_client.stream_prompt(
                    prompt,
                    cwd=REPO_ROOT,
                    model=eff["model"] or None,
                    effort=eff["effort"] or None,
                    agent=eff["agent"] or None,
                    mode=eff["mode"] or None,
                    print_timeout=eff["timeout"] or None,
                    sandbox=eff["sandbox"],
                    disable_slash_commands=eff["disable_slash_commands"],
                ):
                    if ev["type"] == "init":
                        continue
                    if ev["type"] == "delta":
                        chunks.append(ev["text"])
                        if not self._sse_send("delta", {"text": ev["text"]}):
                            return
                    elif ev["type"] == "error":
                        self._sse_send("error", {"error": ev["error"]})
                        return
                    elif ev["type"] == "done":
                        full = "".join(chunks) or ev.get("text", "")
                        meta = ev.get("meta") if isinstance(ev.get("meta"), dict) else {}
                        self._sse_send("done", {"text": full, "meta": meta})
                        return
                return

            if path == "/api/drafts":
                content = str(body.get("content") or "").strip()
                if not content:
                    self._error("Draft content is required", 400)
                    return
                mode = str(body.get("mode") or "post")
                topic = str(body.get("topic") or "")
                premium = bool(body.get("premium", True))
                self._json({"draft": state.save_draft(self.server.state_dir, content=content, mode=mode, topic=topic, premium=premium)}, 201)
                return

            m_posted = re.match(r"^/api/drafts/(\d+)/posted$", path)
            if m_posted:
                draft = state.mark_draft_posted(self.server.state_dir, int(m_posted.group(1)))
                self._json({"draft": draft})
                return

            if path == "/api/cleaner/import-archive":
                raw = str(body.get("content") or "")
                accounts = state.cleaner_mod.parse_following_js(raw)
                conn = state.cleaner_mod.connect_db(self.server.state_dir)
                try:
                    stats = state.cleaner_mod.upsert_accounts(conn, accounts)
                finally:
                    conn.close()
                state.cleaner_mod.sync_cleaner_markdown(self.server.state_dir)
                self._json({"parsed": len(accounts), **stats, "summary": state.cleaner_mod.get_summary(self.server.state_dir)})
                return

            if path == "/api/cleaner/import-paste":
                raw = str(body.get("content") or "")
                accounts = state.cleaner_mod.parse_following_paste(raw)
                conn = state.cleaner_mod.connect_db(self.server.state_dir)
                try:
                    stats = state.cleaner_mod.upsert_accounts(conn, accounts)
                finally:
                    conn.close()
                state.cleaner_mod.sync_cleaner_markdown(self.server.state_dir)
                self._json({"parsed": len(accounts), **stats, "summary": state.cleaner_mod.get_summary(self.server.state_dir)})
                return

            if path == "/api/cleaner/classify":
                mode = str(body.get("mode") or "ai").lower()
                batch_size = max(1, min(60, int(body.get("limit", 25))))
                if mode == "offline":
                    res = state.heuristic_score_with_preset(
                        self.server.state_dir,
                        only_unclassified=bool(body.get("only_unclassified", True)),
                    )
                    self._json({"mode": "offline", **res, "summary": state.cleaner_mod.get_summary(self.server.state_dir)})
                    return

                # AI classification via headless `agy` JSON schema
                listing = state.cleaner_mod.list_accounts(
                    self.server.state_dir,
                    bucket="UNCLASSIFIED" if body.get("only_unclassified", True) else None,
                    status="active",
                    limit=batch_size,
                )
                candidates = [
                    a for a in listing["accounts"]
                    if not a["protected"] and (a["bio"] or a["display_name"] or a["handle"])
                ]
                if not candidates:
                    self._json({"mode": "ai", "applied": 0, "message": "No unclassified accounts with bios/handles found."})
                    return
                eff = state.resolve_effective_agy_options(
                    self.server.state_dir, "cleaner", body.get("agy_options")
                )
                prompt = agy_client.build_cleaner_classify_prompt(
                    candidates,
                    voice_md=state.read_state_file(self.server.state_dir, "voice.md"),
                )
                agy_meta: dict[str, Any] = {}
                payload = agy_client.run_structured(
                    prompt,
                    agy_client.CLEANER_CLASSIFICATION_SCHEMA,
                    cwd=REPO_ROOT,
                    model=eff["model"] or None,
                    effort=eff["effort"] or "low",
                    agent=eff["agent"] or None,
                    mode=eff["mode"] or None,
                    print_timeout=eff["timeout"] or None,
                    sandbox=eff["sandbox"],
                    disable_slash_commands=eff["disable_slash_commands"],
                    meta_out=agy_meta,
                )
                items = payload.get("classifications", []) if isinstance(payload, dict) else []
                applied = state.cleaner_mod.apply_classifications(self.server.state_dir, items)
                self._json(
                    {
                        "mode": "ai",
                        **applied,
                        "summary": state.cleaner_mod.get_summary(self.server.state_dir),
                        "agy_meta": agy_meta,
                    }
                )
                return

            if path == "/api/cleaner/action":
                updated = state.cleaner_mod.mark_account(
                    self.server.state_dir,
                    row_id=body.get("id"),
                    handle=body.get("handle"),
                    status=body.get("status"),
                    bucket=body.get("bucket"),
                    protected=body.get("protected"),
                )
                self._json(
                    {
                        "account": updated,
                        "summary": state.cleaner_mod.get_summary(self.server.state_dir),
                        "daily_batch": state.cleaner_mod.get_daily_batch(self.server.state_dir),
                    }
                )
                return

            if path == "/api/cleaner/promote-vip":
                limit = max(1, min(50, int(body.get("limit", 20))))
                res = state.cleaner_mod.promote_vips(self.server.state_dir, limit=limit)
                self._json(res)
                return

            if path == "/api/presets/apply":
                preset_id = str(body.get("preset_id") or "quant-ai-cs-math")
                force = bool(body.get("force", True))
                res = state.sprint_mod.apply_preset(self.server.state_dir, preset_id, force=force)
                self._json(res)
                return

            if path == "/api/audit/upload":
                filename = str(body.get("filename") or "analytics.csv")
                csv_text = str(body.get("content") or "")
                if not csv_text.strip():
                    self._error("CSV content is required", 400)
                    return
                res = state.save_audit_run(self.server.state_dir, filename, csv_text)
                self._json(res)
                return

            self._error("Not found", 404)
        except agy_client.AgyError as exc:
            self._error(str(exc), 503)
        except ValueError as exc:
            self._error(str(exc), 400)
        except KeyError as exc:
            self._error(str(exc), 404)
        except Exception as exc:
            self._error(str(exc), 500)

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if not self._check_api_guards(path, mutating=True):
            return

        try:
            body = self._read_json()
            if path == "/api/state/file":
                filename = str(body.get("filename") or "")
                content = str(body.get("content") or "")
                res = state.write_state_file(self.server.state_dir, filename, content)
                self._json(res)
                return

            if path == "/api/settings":
                self._json(state.update_settings(self.server.state_dir, body))
                return

            if path == "/api/agy/surface-options":
                surface = str(body.get("surface") or "")
                options = body.get("options") if isinstance(body.get("options"), dict) else {}
                reset = bool(body.get("reset", False))
                save_as_default = bool(body.get("save_as_default", False))
                self._json(
                    state.update_surface_override(
                        self.server.state_dir,
                        surface,
                        options,
                        reset=reset,
                        save_as_default=save_as_default,
                    )
                )
                return

            self._error("Not found", 404)
        except ValueError as exc:
            self._error(str(exc), 400)
        except Exception as exc:
            self._error(str(exc), 500)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if not self._check_api_guards(path, mutating=True):
            return

        if path == "/api/coach/chat":
            self._json(state.reset_coach_chat(self.server.state_dir, clear_history=True))
            return

        m_draft = re.match(r"^/api/drafts/(\d+)$", path)
        if m_draft:
            ok = state.delete_draft(self.server.state_dir, int(m_draft.group(1)))
            if ok:
                self._json({"deleted": True})
            else:
                self._error("Draft not found", 404)
            return

        self._error("Not found", 404)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the local X Account Growth Coach PWA server")
    parser.add_argument("--host", default=None, help="Bind host (default 127.0.0.1)")
    parser.add_argument("--bind", choices=("localhost", "tailscale", "lan"), default="localhost")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--state-dir", default=None, help="Override $X_STATE directory")
    parser.add_argument("--pin", default=None, help="Custom PIN for non-loopback bindings")
    args = parser.parse_args(argv)

    host = _resolve_bind_host(args.bind, args.host)
    require_auth = not _is_loopback_host(host)
    state_dir = state.sprint_mod.resolve_state_dir(args.state_dir)

    srv = CoachServer(
        (host, args.port),
        state_dir,
        require_auth=require_auth,
        auth_pin=args.pin,
    )
    bound_host, bound_port = srv.server_address[:2]
    print(f"X Account Growth Coach listening on http://{bound_host}:{bound_port}")
    print(f"State directory: {state_dir}")
    if require_auth:
        print(f"Remote access enabled (Tailscale/LAN) — PIN: {srv.auth_pin} | Token: {srv.auth_token}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
