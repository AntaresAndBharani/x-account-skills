#!/usr/bin/env python3
"""
test_security_hardening.py - regression tests for automated security audit fixes:
DNS-rebinding Host allow-list, PIN/token brute-force lockout, and
untrusted `profile_url` sanitization in the follow cleaner.
"""

import http.client
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import server, state  # noqa: E402

cleaner = state.cleaner_mod


def _raw_req(port, method, path, *, host=None, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        hdrs = {"Content-Type": "application/json"}
        if headers:
            hdrs.update(headers)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", host if host is not None else f"127.0.0.1:{port}")
        for k, v in hdrs.items():
            conn.putheader(k, v)
        conn.putheader("Content-Length", str(len(data) if data else 0))
        conn.endheaders(data)
        resp = conn.getresponse()
        return resp.status, resp.read().decode("utf-8")
    finally:
        conn.close()


class _ServerMixin:
    def _start(self, state_dir, *, require_auth):
        srv = server.CoachServer(
            ("127.0.0.1", 0),
            state_dir,
            require_auth=require_auth,
            auth_pin="135790",
            auth_token="tok-xyz",
        )
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv, srv.server_address[1]


class TestHostHeaderHelper(unittest.TestCase):
    def test_hostname_parsing(self):
        self.assertEqual(server._host_header_hostname("127.0.0.1:8765"), "127.0.0.1")
        self.assertEqual(server._host_header_hostname("LocalHost:1"), "localhost")
        self.assertEqual(server._host_header_hostname("[::1]:8765"), "::1")
        self.assertEqual(server._host_header_hostname("evil.example.com"), "evil.example.com")
        self.assertEqual(server._host_header_hostname(""), "")


class TestDnsRebindingGuard(_ServerMixin, unittest.TestCase):
    def test_loopback_mode_rejects_foreign_host_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            _srv, port = self._start(Path(tmp), require_auth=False)
            for host in ("127.0.0.1:%d" % port, "localhost:%d" % port, "[::1]:%d" % port):
                st, _ = _raw_req(port, "GET", "/api/dashboard", host=host)
                self.assertEqual(st, 200, host)

            # Rebinding attacker: matching Origin/Host on an attacker domain
            evil = f"rebind.attacker.example:{port}"
            st, _ = _raw_req(port, "GET", "/api/state/file?name=voice.md", host=evil)
            self.assertEqual(st, 403)
            st, _ = _raw_req(
                port,
                "PUT",
                "/api/state/file",
                host=evil,
                body={"filename": "voice.md", "content": "pwned"},
                headers={"Origin": f"http://{evil}"},
            )
            self.assertEqual(st, 403)
            self.assertNotEqual((Path(tmp) / "voice.md").read_text(encoding="utf-8"), "pwned")
            st, _ = _raw_req(port, "GET", "/api/health", host="")
            self.assertEqual(st, 403)

    def test_remote_mode_allows_any_host_but_requires_auth(self):
        with tempfile.TemporaryDirectory() as tmp:
            _srv, port = self._start(Path(tmp), require_auth=True)
            st, _ = _raw_req(port, "GET", "/api/dashboard", host="coach.tailnet.example:1")
            self.assertEqual(st, 401)
            st, _ = _raw_req(
                port, "GET", "/api/dashboard", host="coach.tailnet.example:1", headers={"X-Coach-Token": "tok-xyz"}
            )
            self.assertEqual(st, 200)


class TestAuthBruteForceLockout(_ServerMixin, unittest.TestCase):
    def test_login_locks_out_after_repeated_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            _srv, port = self._start(Path(tmp), require_auth=True)
            for _ in range(server.MAX_AUTH_FAILURES):
                st, _ = _raw_req(port, "POST", "/api/auth/login", body={"pin": "000000"})
                self.assertEqual(st, 401)
            # Even the correct PIN is refused while locked out
            st, _ = _raw_req(port, "POST", "/api/auth/login", body={"pin": "135790"})
            self.assertEqual(st, 429)
            # Header-based guessing is also blocked during lockout
            st, _ = _raw_req(port, "GET", "/api/dashboard", headers={"X-Coach-Token": "tok-xyz"})
            self.assertEqual(st, 401)

    def test_header_token_failures_count_toward_lockout(self):
        with tempfile.TemporaryDirectory() as tmp:
            srv, port = self._start(Path(tmp), require_auth=True)
            for _ in range(server.MAX_AUTH_FAILURES):
                _raw_req(port, "GET", "/api/dashboard", headers={"X-Coach-Token": "guess"})
            self.assertTrue(srv.auth_locked_out("127.0.0.1"))
            srv.clear_auth_failures("127.0.0.1")
            st, _ = _raw_req(port, "POST", "/api/auth/login", body={"pin": "135790"})
            self.assertEqual(st, 200)


class TestProfileUrlSanitization(unittest.TestCase):
    def test_safe_profile_url_allowlist(self):
        self.assertEqual(cleaner.safe_profile_url("https://x.com/alice"), "https://x.com/alice")
        self.assertEqual(
            cleaner.safe_profile_url("https://twitter.com/intent/user?user_id=1"),
            "https://twitter.com/intent/user?user_id=1",
        )
        for bad in (
            "javascript:alert(document.cookie)",
            "JAVASCRIPT:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "http://x.com/alice",
            "https://evil.example.com/x.com",
            "https://x.com.evil.example/alice",
            "https://user@x.com/alice",
            "https://x.com:8443/alice",
            "https://x.com:bad/alice",
            " java\tscript:alert(1)",
            "",
            None,
        ):
            self.assertEqual(cleaner.safe_profile_url(bad), "", bad)

    def test_archive_import_drops_malicious_user_link(self):
        raw = json.dumps(
            [
                {"following": {"accountId": "111", "userLink": "javascript:alert(1)"}},
                {"following": {"accountId": "222", "userLink": "https://twitter.com/intent/user?user_id=222"}},
                {"following": {"accountId": "33&x=\"><", "userLink": ""}},
            ]
        )
        accounts = cleaner.parse_following_js("window.YTD.following.part0 = " + raw)
        by_id = {a["account_id"]: a for a in accounts}
        self.assertEqual(by_id["111"]["profile_url"], "https://x.com/intent/user?user_id=111")
        self.assertEqual(by_id["222"]["profile_url"], "https://twitter.com/intent/user?user_id=222")
        self.assertNotIn('"', by_id['33&x="><']["profile_url"])

        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp)
            conn = cleaner.connect_db(state_dir)
            try:
                cleaner.upsert_accounts(
                    conn,
                    [{"account_id": "999", "handle": None, "profile_url": "javascript:alert(1)", "source": "paste"}],
                )
                # Simulate a legacy row stored before the fix
                conn.execute("UPDATE follows SET profile_url = ? WHERE account_id = ?", ("javascript:x", "999"))
                conn.commit()
            finally:
                conn.close()
            listing = cleaner.list_accounts(state_dir, status="all")
            urls = [a["profile_url"] for a in listing["accounts"]]
            self.assertTrue(urls)
            for u in urls:
                self.assertTrue(u.startswith("https://x.com/"), u)

    def test_frontend_validates_profile_href(self):
        js = (ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("function safeXUrl", js)
        self.assertIn("href: profileHref", js)
        self.assertNotIn("href: acc.profile_url", js)


class TestHealthEndpointDisclosure(_ServerMixin, unittest.TestCase):
    def test_unauthenticated_remote_health_hides_agy_details(self):
        from unittest import mock

        from app import agy_client

        fake = {"available": True, "binary": "/home/someone/.local/bin/agy", "version": "agy 9.9", "message": "ready"}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(
            agy_client, "check_health", return_value=fake
        ) as probe:
            _srv, port = self._start(Path(tmp), require_auth=True)
            st, raw = _raw_req(port, "GET", "/api/health", host="coach.tailnet.example:1")
            self.assertEqual(st, 200)
            body = json.loads(raw)
            self.assertFalse(body["authenticated"])
            self.assertTrue(body["require_auth"])
            self.assertNotIn("/home/someone", raw)
            self.assertNotIn("agy 9.9", raw)
            self.assertIsNone(body["agy"]["binary"])
            probe.assert_not_called()

            st, raw = _raw_req(
                port, "GET", "/api/health", host="coach.tailnet.example:1", headers={"X-Coach-Token": "tok-xyz"}
            )
            self.assertEqual(st, 200)
            body = json.loads(raw)
            self.assertTrue(body["authenticated"])
            self.assertEqual(body["agy"]["version"], "agy 9.9")


class TestHookScoreOptionInjection(unittest.TestCase):
    def test_dash_prefixed_hooks_are_scored_not_parsed_as_options(self):
        from app import tools_bridge

        for hook in ("--help", "-h", "--input=/etc/hostname", "- 5 lessons from shipping a quant model"):
            res = tools_bridge.score_hook(hook)
            self.assertNotEqual(res.get("verdict"), "ERROR", (hook, res))
            self.assertEqual(res.get("hook"), hook)
            self.assertIn("score", res)


if __name__ == "__main__":
    unittest.main()
