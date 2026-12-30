#!/usr/bin/env python3
"""
test_app_server.py - zero-dependency integration tests for app/server.py,
security middleware (PIN/token auth, CSRF, path traversal), offline studio
lints, audit upload, follow cleaner routes, and mocked `agy` CLI JSON/SSE flows.
"""

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import agy_client, server, state  # noqa: E402


def _http_req(
    base_url: str,
    path: str,
    *,
    method: str = "GET",
    body: dict | None = None,
    headers: dict[str, str] | None = None,
):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req_headers = {"Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(f"{base_url}{path}", data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, dict(resp.headers), raw
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        return err.code, dict(err.headers), raw


class TestCoachConversationIdGuard(unittest.TestCase):
    def test_malformed_conversation_id_from_agy_is_cleared_not_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            state.set_coach_conversation_id(state_dir, "conv_abc-123")
            self.assertEqual(state.get_coach_conversation_id(state_dir), "conv_abc-123")
            state.set_coach_conversation_id(state_dir, "--bad flag")
            self.assertEqual(state.get_coach_conversation_id(state_dir), "")


class TestAppServer(unittest.TestCase):
    def _start_server(self, state_dir: Path, *, require_auth: bool = False, auth_pin: str = "654321"):
        srv = server.CoachServer(
            ("127.0.0.1", 0),
            state_dir,
            require_auth=require_auth,
            auth_pin=auth_pin,
            auth_token="test-token-abc",
        )
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        port = srv.server_address[1]
        return srv, t, f"http://127.0.0.1:{port}"

    def test_end_to_end_offline_endpoints_and_security(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            srv, _thread, base = self._start_server(state_dir, require_auth=False)
            try:
                # Static PWA shell served
                st, _, html = _http_req(base, "/")
                self.assertEqual(st, 200)
                self.assertIn("X Growth Coach", html)

                # Health + dashboard
                st, _, raw = _http_req(base, "/api/health")
                self.assertEqual(st, 200)
                self.assertTrue(json.loads(raw)["ok"])

                st, _, raw = _http_req(base, "/api/dashboard")
                self.assertEqual(st, 200)
                dash = json.loads(raw)
                self.assertEqual(len(dash["sprints"]), 26)

                # Studio lint offline
                st, _, raw = _http_req(
                    base,
                    "/api/studio/lint",
                    method="POST",
                    body={
                        "text": "Nobody tells you most backtests fail from data leakage — not weak models.",
                        "mode": "post",
                        "premium": True,
                    },
                )
                self.assertEqual(st, 200)
                lint = json.loads(raw)
                self.assertEqual(lint["hook"]["formula"], "Nobody Tells You")
                self.assertNotIn("—", lint["humanized"]["text"])

                # Save draft & mark posted -> appends to log.md
                st, _, raw = _http_req(
                    base,
                    "/api/drafts",
                    method="POST",
                    body={"content": "Simple baselines shipped cleanly beat fragile ensembles.", "mode": "post", "topic": "ml"},
                )
                self.assertEqual(st, 201)
                draft_id = json.loads(raw)["draft"]["id"]

                st, _, _ = _http_req(base, f"/api/drafts/{draft_id}/posted", method="POST", body={})
                self.assertEqual(st, 200)
                self.assertIn("Simple baselines", (state_dir / "log.md").read_text(encoding="utf-8"))

                # Cleaner paste + offline heuristic
                st, _, raw = _http_req(
                    base,
                    "/api/cleaner/import-paste",
                    method="POST",
                    body={"content": "Alice\n@alice_quant\nFollowing\nQuantitative trading, stochastic calculus, ML.\n"},
                )
                self.assertEqual(st, 200)
                self.assertEqual(json.loads(raw)["inserted"], 1)

                st, _, raw = _http_req(base, "/api/cleaner/classify", method="POST", body={"mode": "offline"})
                self.assertEqual(st, 200)
                self.assertEqual(json.loads(raw)["scored"], 1)

                # Path traversal blocked on state files
                st, _, _ = _http_req(base, "/api/state/file?name=../plugin.json")
                self.assertEqual(st, 400)

                # CSRF origin mismatch rejected
                st, _, _ = _http_req(
                    base,
                    "/api/followers",
                    method="POST",
                    body={"followers": 200},
                    headers={"Origin": "https://evil.example.com"},
                )
                self.assertEqual(st, 403)

                # Valid audit CSV upload
                csv_text = "\n".join([
                    "Date,Post text,Post link,Impressions,Likes,Engagements,Replies,Reposts,Bookmarks,Shares,New follows",
                    '2026-09-01,"I lost 12% on one leakage bug.",https://x.com/me/status/1,1000,50,80,12,8,6,4,3',
                    '2026-09-02,"Read this https://t.co/x",https://x.com/me/status/2,1000,5,8,1,0,0,0,0',
                ])
                st, _, raw = _http_req(
                    base, "/api/audit/upload", method="POST", body={"filename": "test.csv", "content": csv_text}
                )
                self.assertEqual(st, 200)
                self.assertEqual(json.loads(raw)["report"]["posts"], 2)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_remote_auth_and_mocked_agy_json_and_sse(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            srv, _thread, base = self._start_server(state_dir, require_auth=True, auth_pin="246810")
            try:
                # Unauthenticated call blocked
                st, _, _ = _http_req(base, "/api/dashboard")
                self.assertEqual(st, 401)

                # Wrong PIN rejected
                st, _, _ = _http_req(base, "/api/auth/login", method="POST", body={"pin": "000000"})
                self.assertEqual(st, 401)

                # Correct PIN grants session cookie
                st, hdrs, _ = _http_req(base, "/api/auth/login", method="POST", body={"pin": "246810"})
                self.assertEqual(st, 200)
                cookie = hdrs.get("Set-Cookie", "").split(";", 1)[0]
                self.assertTrue(cookie.startswith("x_coach_session="))

                auth_hdrs = {"Cookie": cookie}
                st, _, _ = _http_req(base, "/api/dashboard", headers=auth_hdrs)
                self.assertEqual(st, 200)

                # Seed one account for mocked AI classification
                _http_req(
                    base,
                    "/api/cleaner/import-paste",
                    method="POST",
                    body={"content": "Bob\n@bob_math\nFollowing\nApplied math and probability.\n"},
                    headers=auth_hdrs,
                )
                bob_id = json.loads(
                    _http_req(base, "/api/cleaner/accounts", headers=auth_hdrs)[2]
                )["accounts"][0]["id"]

                with mock.patch.object(
                    agy_client,
                    "run_structured",
                    return_value={
                        "classifications": [
                            {"id": bob_id, "bucket": "VIP_ENGAGE", "score": 92, "rationale": "Strong math fit"}
                        ]
                    },
                ):
                    st, _, raw = _http_req(
                        base,
                        "/api/cleaner/classify",
                        method="POST",
                        body={"mode": "ai", "limit": 10},
                        headers=auth_hdrs,
                    )
                    self.assertEqual(st, 200)
                    self.assertEqual(json.loads(raw)["applied"], 1)

                # Mocked SSE streaming for Coach Chat
                def fake_stream(*_args, **_kwargs):
                    yield {"type": "delta", "text": "Focus "}
                    yield {"type": "delta", "text": "on replies."}
                    yield {"type": "done", "text": "Focus on replies."}

                with mock.patch.object(agy_client, "stream_prompt", side_effect=fake_stream):
                    st, _, raw = _http_req(
                        base,
                        "/api/coach/chat",
                        method="POST",
                        body={"message": "What should I do today?"},
                        headers=auth_hdrs,
                    )
                    self.assertEqual(st, 200)
                    self.assertIn("event: delta", raw)
                    self.assertIn("Focus ", raw)
                    self.assertIn("event: done", raw)
            finally:
                srv.shutdown()
                srv.server_close()

    def test_agy_stream_parser_and_missing_binary_error(self):
        ev = agy_client.parse_stream_event_line('{"event":"ACTIVE","step":{"text_delta":"hello"}}')
        self.assertEqual(ev, {"type": "delta", "text": "hello"})

        ev_done = agy_client.parse_stream_event_line('{"event":"result","result":"final text"}')
        self.assertEqual(ev_done, {"type": "done", "text": "final text"})

        with mock.patch.object(agy_client, "find_agy_binary", return_value=None):
            health = agy_client.check_health()
            self.assertFalse(health["available"])
            with self.assertRaises(agy_client.AgyError):
                agy_client.run_structured("hi", agy_client.SPRINT_TEXT_SCHEMA)

    def test_agy_options_validation_command_builder_and_discovery(self):
        cmd = agy_client.build_command(
            "hello",
            output_format="stream-json",
            model="gemini-4-neon-high",
            effort="xhigh",
            agent="thread-editor",
            mode="plan",
            print_timeout="5m",
            sandbox=True,
            disable_slash_commands=True,
            conversation_id="conv_123-abc",
            binary="/usr/bin/agy",
        )
        self.assertEqual(
            cmd,
            [
                "/usr/bin/agy",
                "-p",
                "hello",
                "--output-format",
                "stream-json",
                "--model",
                "gemini-4-neon-high",
                "--effort",
                "xhigh",
                "--agent",
                "thread-editor",
                "--mode",
                "plan",
                "--print-timeout",
                "5m",
                "--sandbox",
                "--disable-slash-commands",
                "--conversation",
                "conv_123-abc",
            ],
        )

        # mode="default" is omitted
        cmd_def = agy_client.build_command("hi", mode="default", binary="agy")
        self.assertNotIn("--mode", cmd_def)

        # Reject flag injection & invalid option values
        for bad in (
            {"model": "--evil"},
            {"agent": "-bad"},
            {"conversation_id": "--conv"},
            {"effort": "turbo"},
            {"mode": "yolo"},
            {"timeout": "5days"},
        ):
            with self.assertRaises(ValueError, msg=f"Should reject {bad}"):
                agy_client.normalize_options(bad)

        # Real stream-json init / step_update / result dict parsing
        ev_init = agy_client.parse_stream_event_line(
            json.dumps({"event": "init", "conversation_id": "abc-1", "init": {"model": "gemini-helium-high"}})
        )
        self.assertEqual(ev_init["type"], "init")
        self.assertEqual(ev_init["conversation_id"], "abc-1")

        ev_delta = agy_client.parse_stream_event_line(
            json.dumps({"event": "step_update", "step_update": {"text_delta": "chunk"}})
        )
        self.assertEqual(ev_delta, {"type": "delta", "text": "chunk"})

        ev_res = agy_client.parse_stream_event_line(
            json.dumps(
                {
                    "event": "result",
                    "result": {
                        "status": "SUCCESS",
                        "response": "final",
                        "conversation_id": "abc-1",
                        "duration_seconds": 1.25,
                        "usage": {"total_tokens": 321},
                    },
                }
            )
        )
        self.assertEqual(ev_res["type"], "done")
        self.assertEqual(ev_res["text"], "final")
        self.assertEqual(ev_res["usage"]["total_tokens"], 321)

        ev_err = agy_client.parse_stream_event_line(
            json.dumps({"event": "result", "result": {"status": "ERROR", "error": "boom"}})
        )
        self.assertEqual(ev_err, {"type": "error", "error": "boom"})

        # Discovery parsing + offline fallback
        models = agy_client._parse_models_output(
            "gemini-4-neon-high  Gemini Neon (High)\ngemini-pro-orchestrator-neon  Orchestrator (Neon)\n"
        )
        self.assertEqual(len(models), 2)
        self.assertFalse(models[0]["fixed_effort"])
        self.assertTrue(models[1]["fixed_effort"])

        agents = agy_client._parse_agents_output("thread-editor  Edits threads\n")
        self.assertEqual(agents[0]["name"], "thread-editor")

        with mock.patch.object(agy_client, "find_agy_binary", return_value=None):
            caps = agy_client.discover_capabilities(force_refresh=True)
            self.assertEqual(caps["models"], [])
            self.assertEqual(caps["agents"], [])
            self.assertIn("xhigh", caps["efforts"])

    def test_surface_overrides_reset_save_default_and_html_slots(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            srv, _thread, base = self._start_server(state_dir, require_auth=False)
            try:
                # Static HTML contains all 4 agy bar mount points and upgraded settings controls
                st, _, html = _http_req(base, "/")
                self.assertEqual(st, 200)
                for marker in (
                    "agy-bar-coach",
                    "agy-bar-sprint",
                    "agy-bar-studio",
                    "agy-bar-cleaner",
                    "set-agy-model-select",
                    "btn-refresh-agy",
                ):
                    self.assertIn(marker, html)

                # GET /api/agy/options
                st, _, raw = _http_req(base, "/api/agy/options")
                self.assertEqual(st, 200)
                opts = json.loads(raw)
                self.assertIn("coach_chat", opts["surface_overrides"])
                self.assertEqual(opts["defaults"]["agy_triage_effort"], "low")

                # Invalid surface / option returns 400
                st, _, _ = _http_req(
                    base,
                    "/api/agy/surface-options",
                    method="PUT",
                    body={"surface": "bogus", "options": {}},
                )
                self.assertEqual(st, 400)
                st, _, _ = _http_req(
                    base,
                    "/api/agy/surface-options",
                    method="PUT",
                    body={"surface": "studio", "options": {"model": "--bad"}},
                )
                self.assertEqual(st, 400)

                # Sticky override on coach_chat
                st, _, raw = _http_req(
                    base,
                    "/api/agy/surface-options",
                    method="PUT",
                    body={
                        "surface": "coach_chat",
                        "options": {
                            "model": "gemini-4-neon-high",
                            "effort": "high",
                            "agent": "x-strategist",
                            "mode": "plan",
                            "timeout": "10m",
                            "sandbox": True,
                            "disable_slash_commands": True,
                        },
                    },
                )
                self.assertEqual(st, 200)
                saved = json.loads(raw)
                self.assertEqual(saved["surface_overrides"]["coach_chat"]["model"], "gemini-4-neon-high")

                # Mock stream_prompt verifying coach_chat forwards sticky options + saves conv_id + meta_json
                captured = {}

                def fake_stream(_prompt, **kwargs):
                    captured.update(kwargs)
                    yield {"type": "init", "conversation_id": "conv-abc-99"}
                    yield {"type": "delta", "text": "Solid plan."}
                    yield {
                        "type": "done",
                        "text": "Solid plan.",
                        "meta": {
                            "model": kwargs.get("model"),
                            "effort": kwargs.get("effort"),
                            "conversation_id": "conv-abc-99",
                            "duration_seconds": 1.4,
                            "usage": {"total_tokens": 555},
                        },
                    }

                with mock.patch.object(agy_client, "stream_prompt", side_effect=fake_stream):
                    st, _, raw = _http_req(
                        base,
                        "/api/coach/chat",
                        method="POST",
                        body={"message": "Help plan Sprint 1"},
                    )
                    self.assertEqual(st, 200)
                    self.assertEqual(captured["model"], "gemini-4-neon-high")
                    self.assertEqual(captured["effort"], "high")
                    self.assertEqual(captured["agent"], "x-strategist")
                    self.assertEqual(captured["mode"], "plan")
                    self.assertEqual(captured["print_timeout"], "10m")
                    self.assertTrue(captured["sandbox"])
                    self.assertTrue(captured["disable_slash_commands"])
                    self.assertIn("conv-abc-99", raw)

                # History retains meta and coach_conversation_id
                st, _, raw = _http_req(base, "/api/coach/chat")
                chat_data = json.loads(raw)
                self.assertEqual(chat_data["coach_conversation_id"], "conv-abc-99")
                self.assertEqual(chat_data["messages"][-1]["meta"]["usage"]["total_tokens"], 555)

                # Reset clears conversation id without wiping history
                st, _, raw = _http_req(
                    base, "/api/coach/chat/reset", method="POST", body={"clear_history": False}
                )
                self.assertEqual(st, 200)
                self.assertEqual(json.loads(raw)["coach_conversation_id"], "")

                # Save as default promotes coach_chat options to global defaults and clears sticky override
                st, _, raw = _http_req(
                    base,
                    "/api/agy/surface-options",
                    method="PUT",
                    body={"surface": "coach_chat", "options": {}, "save_as_default": True},
                )
                self.assertEqual(st, 200)
                promoted = json.loads(raw)
                self.assertEqual(promoted["defaults"]["agy_model"], "gemini-4-neon-high")
                self.assertEqual(promoted["surface_overrides"]["coach_chat"]["model"], "")

                # Reset clears studio override cleanly
                _http_req(
                    base,
                    "/api/agy/surface-options",
                    method="PUT",
                    body={"surface": "studio", "options": {"effort": "xhigh"}},
                )
                st, _, raw = _http_req(
                    base,
                    "/api/agy/surface-options",
                    method="PUT",
                    body={"surface": "studio", "reset": True},
                )
                self.assertEqual(st, 200)
                self.assertEqual(json.loads(raw)["surface_overrides"]["studio"]["effort"], "")

                # Cleaner still defaults to agy_triage_effort ('low') even when global agy_effort is 'high'
                cleaner_captured = {}

                def fake_run_structured(*_args, **kwargs):
                    cleaner_captured.update(kwargs)
                    return {"classifications": []}

                _http_req(
                    base,
                    "/api/cleaner/import-paste",
                    method="POST",
                    body={"content": "Eve\n@eve_cs\nFollowing\nAlgorithms and systems.\n"},
                )
                with mock.patch.object(agy_client, "run_structured", side_effect=fake_run_structured):
                    st, _, _ = _http_req(
                        base,
                        "/api/cleaner/classify",
                        method="POST",
                        body={"mode": "ai", "limit": 5},
                    )
                    self.assertEqual(st, 200)
                    self.assertEqual(cleaner_captured["effort"], "low")
                    self.assertEqual(cleaner_captured["model"], "gemini-4-neon-high")
            finally:
                srv.shutdown()
                srv.server_close()

    def test_task_guides_api_and_ui_markers(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            srv, _thread, base = self._start_server(state_dir, require_auth=False)
            try:
                # HTML, JS, CSS, and SW markers
                st, _, html = _http_req(base, "/")
                self.assertEqual(st, 200)
                for marker in ("btn-today-toggle-all", "btn-gates-toggle-all", "gates-progress"):
                    self.assertIn(marker, html)

                st, _, js = _http_req(base, "/app.js")
                self.assertEqual(st, 200)
                for marker in ("renderChecklist", "runTaskAction", "aria-expanded", "checklistExpanded"):
                    self.assertIn(marker, js)
                self.assertNotIn("innerHTML", js)

                st, _, css = _http_req(base, "/styles.css")
                self.assertEqual(st, 200)
                for marker in (".task-row", ".task-guide", ".task-ready-box", ".checklist-head-actions"):
                    self.assertIn(marker, css)

                # GET /api/dashboard includes guide metadata on today_tasks and phase_gates
                st, _, raw = _http_req(base, "/api/dashboard")
                self.assertEqual(st, 200)
                dash = json.loads(raw)
                self.assertTrue(dash["today_tasks"])
                self.assertTrue(dash["phase_gates"])
                for item in dash["today_tasks"] + dash["phase_gates"]:
                    guide = item.get("guide")
                    self.assertIsInstance(guide, dict)
                    self.assertTrue(guide.get("goal"))
                    self.assertTrue(guide.get("steps"))
                    self.assertTrue(guide.get("ready_when"))

                # POST /api/today/toggle keeps guide metadata
                tkey = dash["today_tasks"][0]["task_key"]
                st, _, raw = _http_req(
                    base,
                    "/api/today/toggle",
                    method="POST",
                    body={"task_key": tkey, "done": True},
                )
                self.assertEqual(st, 200)
                tog = json.loads(raw)
                self.assertTrue(all(isinstance(t.get("guide"), dict) for t in tog["tasks"]))

                # GET /api/sprints includes guide metadata on all 15 gates
                st, _, raw = _http_req(base, "/api/sprints")
                self.assertEqual(st, 200)
                road = json.loads(raw)
                self.assertEqual(len(road["gates"]), 15)
                self.assertTrue(all(isinstance(g.get("guide"), dict) for g in road["gates"]))

                # POST /api/sprints/gate returns hydrated guide metadata
                gkey = dash["phase_gates"][0]["gate_key"]
                st, _, raw = _http_req(
                    base,
                    "/api/sprints/gate",
                    method="POST",
                    body={"gate_key": gkey, "done": True},
                )
                self.assertEqual(st, 200)
                gtog = json.loads(raw)
                self.assertTrue(gtog["gate"]["done"])
                self.assertIsInstance(gtog["gate"].get("guide"), dict)
                self.assertTrue(gtog["gate"]["guide"].get("ready_when"))
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
