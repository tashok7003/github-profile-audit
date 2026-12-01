"""Tests for the remote connector server (server/app.py).

Needs the server's dependencies:  pip install -r server/requirements.txt
Skipped automatically when they aren't installed, so the rest of the suite stays dependency-free.
"""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]

try:
    from starlette.testclient import TestClient
    import server.app as srv
except ImportError:                                    # server deps not installed
    srv = None

from test_edge_cases import BLOCKED, GQL, PROFILE, REPOS, http_error, respond  # noqa: E402

HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
           "MCP-Protocol-Version": "2025-06-18"}
GRAPHQL_OK = {"/graphql": {"data": {"user": GQL, "rateLimit": {"cost": 1, "remaining": 4000,
                                                              "resetAt": "2026-12-01T00:00:00Z"}}}}


@unittest.skipIf(srv is None, "server dependencies not installed (pip install -r server/requirements.txt)")
class ConnectorServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):                                 # the MCP session manager can start only once
        cls.client = TestClient(srv.app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def setUp(self):
        srv._cache.clear()
        srv._calls.clear()
        self.env = mock.patch.dict(os.environ, {"GITHUB_TOKEN": "server-token"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.no_gh = mock.patch("shutil.which", return_value=None)
        self.no_gh.start()
        self.addCleanup(self.no_gh.stop)

    def rpc(self, method, params=None):
        r = self.client.post("/mcp", headers=HEADERS,
                             json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})
        self.assertEqual(r.status_code, 200)
        return r.json()

    def call(self, tool, args, routes=None):
        with mock.patch("urllib.request.urlopen", side_effect=respond(routes or {})) as m:
            res = self.rpc("tools/call", {"name": tool, "arguments": args})
        return json.loads(res["result"]["content"][0]["text"]), m.call_count

    def test_handshake_and_tools(self):
        init = self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                       "clientInfo": {"name": "test", "version": "1"}})
        self.assertIn("Never invent numbers", init["result"]["instructions"])
        tools = {t["name"]: t for t in self.rpc("tools/list")["result"]["tools"]}
        self.assertEqual(set(tools), {"audit_github_profile", "compare_github_profiles"})
        for t in tools.values():
            self.assertTrue(t["annotations"]["readOnlyHint"])

    def test_full_audit_includes_activity_trend(self):
        out, _ = self.call("audit_github_profile", {"username": f"https://github.com/{GQL['login']}"}, GRAPHQL_OK)
        self.assertEqual(out["mode"], "full")
        self.assertIn(out["activity_trend"]["level"], {"Active", "At risk"})

    def test_cache_avoids_repeat_github_calls(self):
        _, first = self.call("audit_github_profile", {"username": GQL["login"]}, GRAPHQL_OK)
        out, second = self.call("audit_github_profile", {"username": "@" + GQL["login"].upper()}, GRAPHQL_OK)
        self.assertGreater(first, 0)
        self.assertEqual(second, 0)
        self.assertEqual(out["mode"], "full")

    def test_graphql_down_falls_back_to_no_token_mode(self):
        routes = {"/graphql": BLOCKED, f"/users/{GQL['login']}/repos": REPOS, f"/users/{GQL['login']}": PROFILE}
        out, _ = self.call("audit_github_profile", {"username": GQL["login"]}, routes)
        self.assertTrue(out["mode"].startswith("no-token"))

    def test_github_unreachable_message_is_user_friendly(self):
        out, _ = self.call("audit_github_profile", {"username": "someone"}, {"/graphql": BLOCKED, "/users/": BLOCKED})
        self.assertEqual(out["error_type"], "blocked")
        self.assertIn("try again later", out["error"])
        self.assertNotIn("paste_mode", out)                 # connector users never need to paste

    def test_errors(self):
        out, calls = self.call("audit_github_profile", {"username": "not valid!"})
        self.assertEqual((out["error_type"], calls), ("bad_input", 0))
        out, _ = self.call("audit_github_profile", {"username": "ghost-user-x"},
                           {"/graphql": {"data": {"user": None}, "errors": [{"type": "NOT_FOUND", "message": "Could not resolve"}]},
                            "/users/ghost-user-x": http_error(404)})
        self.assertEqual(out["error_type"], "not_found")

    def test_unexpected_failure_does_not_leak_details(self):
        with mock.patch.object(srv.audit, "audit_user", side_effect=RuntimeError("secret ghp_abc")):
            out, _ = self.call("audit_github_profile", {"username": "someone"})
        self.assertEqual(out["error_type"], "server_error")
        self.assertNotIn("ghp_", json.dumps(out))

    def test_hourly_limit(self):
        with mock.patch.object(srv, "MAX_AUDITS_PER_HOUR", 1):
            self.call("audit_github_profile", {"username": GQL["login"]}, GRAPHQL_OK)
            out, calls = self.call("audit_github_profile", {"username": "another-user"}, GRAPHQL_OK)
        self.assertEqual((out["error_type"], calls), ("rate_limit", 0))

    def test_compare_caps_at_five_and_dedupes(self):
        names = [GQL["login"], GQL["login"], "a", "b", "c", "d", "e"]
        with mock.patch.object(srv.audit, "audit_user", side_effect=lambda u: {"mode": "stub", "username": u}):
            out, _ = self.call("compare_github_profiles", {"usernames": names})
        self.assertEqual(len(out["profiles"]), 5)

    def test_get_on_mcp_endpoint_is_rejected_quickly(self):
        """A stateless JSON server must answer GET with 405, not an endless event stream
        (a hanging GET can make Claude wrongly start an OAuth sign-in)."""
        r = self.client.get("/mcp", headers={"Accept": "text/event-stream"})
        self.assertEqual((r.status_code, r.headers.get("allow")), (405, "POST"))
        self.assertEqual(self.client.delete("/mcp").status_code, 405)

    def test_no_auth_challenge(self):
        r = self.client.post("/mcp", headers=HEADERS, json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                             "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                        "clientInfo": {"name": "claude-ai", "version": "1"}}})
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.headers.get("www-authenticate"))
        for path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-authorization-server"):
            self.assertEqual(self.client.get(path).status_code, 404)

    def test_health_and_home(self):
        h = self.client.get("/health").json()
        self.assertEqual(h["status"], "ok")
        self.assertRegex(h["version"], r"^\d+\.\d+\.\d+$")
        self.assertTrue(self.client.get("/").json()["connector_url"].endswith("/mcp"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
