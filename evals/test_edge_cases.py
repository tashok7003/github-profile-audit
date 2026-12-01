"""Edge cases: restricted environments, network failures and pasted API responses.

Run from the repository root:  python -m unittest discover -s evals -v
No network is used: every GitHub response is simulated from the test fixtures.
"""
import email.message
import io
import json
import sys
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins/github-profile-audit/skills/github-profile-audit/scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit  # noqa: E402
from paste import AuditError, parse_paste  # noqa: E402
from test_agent import FIX, to_rest  # noqa: E402

USERS = json.loads((FIX / "graphql_users.json").read_text())["users"]
GQL = USERS[1]["user"]                               # an ordinary developer with a few repos
PROFILE, REPOS = to_rest(GQL)
for r in REPOS:
    r["owner"] = {"login": GQL["login"]}
    r["id"] = hash(r["name"])


def http_error(code, remaining=None, body=b""):
    h = email.message.Message()
    if remaining is not None:
        h["X-RateLimit-Remaining"] = remaining
    return urllib.error.HTTPError("u", code, "x", h, io.BytesIO(body))


BLOCKED = http_error(403, body=b'{"message":"This GitHub API path is not available: sessions are bound to their configured repositories"}')


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def respond(routes):
    """urlopen replacement: routes maps a URL fragment to a JSON value or an exception."""
    def urlopen(req, timeout=None):
        url = req.full_url
        for frag, val in routes.items():
            if frag in url:
                if isinstance(val, Exception):
                    raise val
                return FakeResponse(json.dumps(val).encode())
        raise AssertionError(f"unexpected URL {url}")
    return urlopen


def run(args, routes=None, token=None, stdin=None):
    buf = io.StringIO()
    patches = [mock.patch.object(sys, "argv", ["audit.py", *args]),
               mock.patch.object(audit, "find_token", return_value=token)]
    if routes is not None:
        patches.append(mock.patch("urllib.request.urlopen", side_effect=respond(routes)))
    if stdin is not None:
        patches.append(mock.patch.object(sys, "stdin", io.StringIO(stdin)))
    with redirect_stdout(buf):
        for p in patches:
            p.start()
        try:
            audit.main()
        except SystemExit:
            pass
        finally:
            for p in patches:
                p.stop()
    return json.loads(buf.getvalue())


def paste_text(*parts):
    return "\n\n".join(parts)


# ---------------------------------------------------------------- environments
class Environments(unittest.TestCase):
    def test_graphql_blocked_falls_back_to_rest(self):
        out = run([GQL["login"]], token="t", routes={
            "/graphql": BLOCKED, f"/users/{GQL['login']}/repos": REPOS, f"/users/{GQL['login']}": PROFILE})
        self.assertTrue(out["mode"].startswith("no-token"))
        self.assertTrue(any("fell back" in w for w in out["warnings"]))

    def test_everything_blocked_gives_paste_instructions(self):
        out = run(["shabari1313"], token="t", routes={"/graphql": BLOCKED, "/users/": BLOCKED})
        self.assertEqual(out["error_type"], "blocked")
        self.assertIn("paste_mode", out)
        self.assertIn("https://api.github.com/users/shabari1313", out["paste_mode"]["urls"])
        self.assertNotIn("rate limit", out["error"].lower())

    def test_rate_limit_is_not_called_blocked(self):
        out = run(["someone"], routes={"/users/": http_error(403, "0")})
        self.assertEqual(out["error_type"], "rate_limit")

    def test_proxy_html_instead_of_json(self):
        def urlopen(req, timeout=None):
            return FakeResponse(b"<html><body>Proxy login</body></html>")
        buf = io.StringIO()
        with mock.patch.object(sys, "argv", ["audit.py", "someone"]), \
             mock.patch.object(audit, "find_token", return_value=None), \
             mock.patch("urllib.request.urlopen", side_effect=urlopen), redirect_stdout(buf):
            with self.assertRaises(SystemExit):
                audit.main()
        self.assertEqual(json.loads(buf.getvalue())["error_type"], "blocked")

    def test_network_down(self):
        out = run(["someone"], routes={"/users/": urllib.error.URLError("Name or service not known")})
        self.assertEqual(out["error_type"], "blocked")

    def test_bad_token_falls_back_without_it(self):
        out = run([GQL["login"]], token="expired", routes={
            "/graphql": http_error(401), f"/users/{GQL['login']}/repos": REPOS, f"/users/{GQL['login']}": PROFILE})
        self.assertTrue(out["mode"].startswith("no-token"))

    def test_unknown_user(self):
        out = run(["no-such-user-xyz"], routes={"/users/": http_error(404)})
        self.assertEqual(out["error_type"], "not_found")

    def test_organization(self):
        org = dict(PROFILE, type="Organization", login="some-org")
        out = run(["some-org"], routes={"/users/some-org": org})
        self.assertEqual(out["error_type"], "not_a_user")

    def test_organization_in_full_mode(self):
        gql_null = {"data": {"user": None}, "errors": [{"type": "NOT_FOUND", "message": "Could not resolve to a User"}]}
        org = dict(PROFILE, type="Organization", login="microsoft")
        out = run(["microsoft"], token="t", routes={"/graphql": gql_null, "/users/microsoft": org})
        self.assertEqual(out["error_type"], "not_a_user")
        self.assertIn("organization", out["error"])
        out = run(["ghost-xyz"], token="t", routes={"/graphql": gql_null, "/users/ghost-xyz": http_error(404)})
        self.assertEqual(out["error_type"], "not_found")

    def test_invalid_usernames(self):
        for bad in ("bad user", "-dash", "x" * 45, "", "github.com/"):
            with self.subTest(bad=bad):
                out = run(["--", bad])
                self.assertEqual(out["error_type"], "bad_input")

    def test_no_username(self):
        self.assertEqual(run([])["error_type"], "bad_input")

    def test_username_forms(self):
        for raw in ("https://github.com/Tashok7003?tab=repositories", "@tashok7003", "github.com/tashok7003/",
                    " tashok7003 ", "https://github.com/tashok7003#readme"):
            self.assertEqual(audit.clean_username(raw).lower(), "tashok7003")


# ---------------------------------------------------------------- pasted API responses
class PasteMode(unittest.TestCase):
    def write(self, text):
        import tempfile
        fd, name = tempfile.mkstemp(suffix=".txt")
        p = Path(name)
        with open(fd, "w", encoding="utf-8") as f:
            f.write(text)
        self.addCleanup(lambda: p.unlink(missing_ok=True))
        return str(p)

    def audit_paste(self, text, *extra):
        return run(["--paste", self.write(text), *extra])

    def reference(self):
        return self.audit_paste(paste_text(json.dumps(PROFILE), json.dumps(REPOS)))

    def test_clean_paste_matches_live_no_token_mode(self):
        live = run([GQL["login"]], routes={f"/users/{GQL['login']}/repos": REPOS, f"/users/{GQL['login']}": PROFILE})
        pasted = self.reference()
        self.assertEqual(pasted["visibility"], live["visibility"])
        self.assertEqual(pasted["repo_checks"], live["repo_checks"])

    def test_code_fences_prose_and_swapped_order(self):
        text = ("Here are the two pages you asked for:\n```json\n" + json.dumps(REPOS, indent=2) +
                "\n```\nand the profile (see [docs]):\n```\n" + json.dumps(PROFILE, indent=2) + "\n```\nthanks!")
        self.assertEqual(self.audit_paste(text)["visibility"], self.reference()["visibility"])

    def test_stdin(self):
        out = run(["--paste", "-"], stdin=paste_text(json.dumps(PROFILE), json.dumps(REPOS)))
        self.assertEqual(out["visibility"], self.reference()["visibility"])

    def test_two_repo_pages_are_merged(self):
        big = dict(PROFILE, public_repos=len(REPOS))
        half = len(REPOS) // 2
        out = self.audit_paste(paste_text(json.dumps(big), json.dumps(REPOS[:half]), json.dumps(REPOS[half:])))
        self.assertEqual(out["repo_checks"]["original_repos"] + out["repo_checks"]["fork_repos"], len(REPOS))
        self.assertFalse(any("only" in w for w in out.get("warnings", [])))

    def test_same_page_pasted_twice_is_deduplicated(self):
        out = self.audit_paste(paste_text(json.dumps(PROFILE), json.dumps(REPOS), json.dumps(REPOS)))
        self.assertEqual(out["visibility"], self.reference()["visibility"])

    def test_incomplete_repo_list_warns_with_next_page_link(self):
        out = self.audit_paste(paste_text(json.dumps(dict(PROFILE, public_repos=250)), json.dumps(REPOS)))
        self.assertTrue(any("page=" in w for w in out["warnings"]))
        self.assertIn("visibility", out)

    def test_profile_only_paste_warns(self):
        out = self.audit_paste(json.dumps(PROFILE))
        self.assertTrue(any("repository list not pasted" in w for w in out["warnings"]))

    def test_empty_repo_list(self):
        out = self.audit_paste(paste_text(json.dumps(dict(PROFILE, public_repos=0)), "[]"))
        self.assertEqual(out["repo_checks"]["original_repos"], 0)

    def test_missing_optional_fields(self):
        slim = [{k: v for k, v in r.items() if k not in ("topics", "license", "homepage", "language")} for r in REPOS]
        self.assertIn("visibility", self.audit_paste(paste_text(json.dumps(PROFILE), json.dumps(slim))))

    def test_cut_off_json(self):
        text = paste_text(json.dumps(PROFILE), json.dumps(REPOS)[:-40])
        out = self.audit_paste(text)
        self.assertEqual(out["error_type"], "bad_paste")
        self.assertIn("cut off", out["error"])

    def test_html_page_instead_of_api(self):
        out = self.audit_paste("<!DOCTYPE html><html><title>tashok7003 (Ashok) · GitHub</title></html>")
        self.assertEqual(out["error_type"], "bad_paste")
        self.assertIn("api.github.com", out["error"])

    def test_pasted_rate_limit_message(self):
        out = self.audit_paste('{"message":"API rate limit exceeded for 1.2.3.4.","documentation_url":"https://docs.github.com"}')
        self.assertEqual(out["error_type"], "rate_limit")

    def test_pasted_not_found(self):
        out = self.audit_paste('{"message":"Not Found","documentation_url":"https://docs.github.com","status":"404"}')
        self.assertEqual(out["error_type"], "not_found")

    def test_repos_of_another_user(self):
        other = [dict(r, owner={"login": "someone-else"}) for r in REPOS]
        out = self.audit_paste(paste_text(json.dumps(PROFILE), json.dumps(other)))
        self.assertEqual(out["error_type"], "bad_paste")

    def test_two_different_profiles(self):
        out = self.audit_paste(paste_text(json.dumps(PROFILE), json.dumps(dict(PROFILE, login="other"))))
        self.assertEqual(out["error_type"], "bad_paste")

    def test_profile_for_wrong_username(self):
        out = self.audit_paste(paste_text(json.dumps(PROFILE), json.dumps(REPOS)), "different-user")
        self.assertEqual(out["error_type"], "bad_paste")

    def test_pasted_organization(self):
        out = self.audit_paste(json.dumps(dict(PROFILE, type="Organization")))
        self.assertEqual(out["error_type"], "not_a_user")

    def test_nothing_or_unrelated_text(self):
        for text in ("", "   ", "hello, here is my profile!", "[1, 2, 3]"):
            with self.subTest(text=text):
                self.assertEqual(self.audit_paste(text)["error_type"], "bad_paste")

    def test_brackets_and_quotes_inside_strings(self):
        tricky = [dict(r, description='Parses {json} & [arrays] ]} with "quotes" \\ backslash') for r in REPOS]
        out = self.audit_paste(paste_text(json.dumps(PROFILE), json.dumps(tricky)))
        self.assertIn("visibility", out)
        self.assertEqual(out["repo_checks"]["original_repos"], self.reference()["repo_checks"]["original_repos"])

    def test_firefox_formatted_view(self):
        viewer = "login\t\"tashok7003\"\nid\t1234\ntype\t\"User\"\npublic_repos\t15\n"
        out = self.audit_paste(viewer)
        self.assertEqual(out["error_type"], "bad_paste")
        self.assertIn("Raw Data", out["error"])

    def test_chrome_pretty_print_header(self):
        text = "Pretty-print ☐\n" + json.dumps(PROFILE) + "\nPretty-print ☐\n" + json.dumps(REPOS)
        self.assertEqual(self.audit_paste(text)["visibility"], self.reference()["visibility"])

    def test_byte_order_mark(self):
        text = "\ufeff" + paste_text(json.dumps(PROFILE), json.dumps(REPOS))
        self.assertIn("visibility", self.audit_paste(text))

    def test_huge_account_extrapolation(self):
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        repos = [{"name": f"r{i}", "fork": i % 4 == 0, "stargazers_count": i, "description": "d",
                  "topics": [], "license": None, "homepage": None, "language": "Go",
                  "pushed_at": "2026-01-01T00:00:00Z", "created_at": "2020-01-01T00:00:00Z"} for i in range(300)]
        f = audit.rest_repo_features("big", {"public_repos": 1200}, repos, now)
        self.assertEqual(f["original_repos"], 900)          # 75% originals, scaled to 1,200 repos
        self.assertEqual(f["fork_pct"], 25.0)

    def test_brand_new_account(self):
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        p = dict(PROFILE, created_at=now, public_repos=0, public_gists=0, followers=0, following=0, bio=None)
        out = self.audit_paste(paste_text(json.dumps(p), "[]"))
        self.assertEqual(out["visibility"]["level"], "High")

    def test_missing_counts_are_exact_beyond_the_name_cap(self):
        many = [{"name": f"repo-{i}", "fork": False, "stargazers_count": 0, "description": None, "topics": [],
                 "license": {"spdx_id": "MIT"} if i == 0 else None, "homepage": None, "language": "Python",
                 "pushed_at": "2026-01-01T00:00:00Z", "created_at": "2025-01-01T00:00:00Z",
                 "owner": {"login": PROFILE["login"]}, "id": i} for i in range(40)]
        out = self.audit_paste(paste_text(json.dumps(dict(PROFILE, public_repos=40)), json.dumps(many)))
        rc = out["repo_checks"]
        self.assertEqual(rc["missing_counts"], {"description": 40, "license": 39, "topics": 40, "demo_link": 40})
        self.assertEqual(len(rc["repos_missing_license"]), 25)          # names capped, count exact
        self.assertIn("missing_counts", out["how_to_read"])

    def test_emoji_and_unicode(self):
        p = dict(PROFILE, bio="👋 Hey there! I’m a data person — ப்ரொஃபைல்", location="Bengaluru, ಭಾರತ")
        out = self.audit_paste(paste_text(json.dumps(p, ensure_ascii=False), json.dumps(REPOS)))
        self.assertIn("visibility", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
