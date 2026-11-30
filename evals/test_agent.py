"""Offline evaluation of the agent: no network, no installs (Python 3.8+ standard library).

Run from the repository root:
    python -m unittest discover -s evals -v

What it checks
  1. Model parity      : the bundled pure-Python scorer reproduces the original XGBoost
                         models' probabilities and labels on 1,500 real training rows
  2. Feature parity    : live GitHub data -> features exactly as the ML project computes them
  3. Model behaviour   : monotonicity (more original work never raises visibility risk),
                         probabilities are valid, the decline threshold is applied
  4. Edge cases        : empty/new accounts, organisations, URLs and @names as input,
                         no-token mode, output schema
"""
import io
import json
import math
import sys
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "plugins/github-profile-audit/skills/github-profile-audit/scripts"
FIX = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(SCRIPTS))

import audit  # noqa: E402
import gh_data  # noqa: E402
import scorer  # noqa: E402

MODELS = {n: scorer.load(f"{n}.json") for n in
          ("visibility_risk_model", "activity_decline_model", "visibility_risk_model_no_token")}


def run_audit(args):
    buf = io.StringIO()
    with mock.patch.object(sys, "argv", ["audit.py", *args]), redirect_stdout(buf):
        try:
            audit.main()
        except SystemExit:
            pass
    return json.loads(buf.getvalue())


class ModelParity(unittest.TestCase):
    """The plugin must give the same answer as the models trained in the ML project."""

    def check(self, name):
        rows = json.loads((FIX / f"parity_{name}.json").read_text())
        worst, same = 0.0, 0
        for r in rows:
            probs, label, _ = scorer.score(MODELS[name], r["features"])
            worst = max(worst, max(abs(probs[k] - v) for k, v in r["expected_probabilities"].items()))
            same += label == r["expected_label"]
        self.assertLess(worst, 1e-5, f"{name}: max probability difference {worst}")
        self.assertEqual(same, len(rows), f"{name}: {len(rows) - same} labels differ")

    def test_visibility_v3(self):
        self.check("visibility_risk_model")

    def test_activity_trend(self):
        self.check("activity_decline_model")

    def test_visibility_no_token(self):
        self.check("visibility_risk_model_no_token")


class FeatureParity(unittest.TestCase):
    """GitHub GraphQL data -> features must match the ML project's training code exactly."""

    def test_features_and_labels(self):
        data = json.loads((FIX / "graphql_users.json").read_text())
        now = datetime.fromisoformat(data["now"])
        for case in data["users"]:
            feats = audit.engineer(gh_data.parse_user(case["user"], now))
            for k, v in case["expected_features"].items():
                self.assertAlmostEqual(float(feats[k]), v, places=6, msg=f"{case['user']['login']}: {k}")
            self.assertEqual(scorer.score(MODELS["visibility_risk_model"], feats)[1], case["expected_visibility"])
            self.assertEqual(scorer.score(MODELS["activity_decline_model"], feats)[1], case["expected_trend"])


def to_rest(u):
    """GraphQL test profile -> the (profile, repos) pair GitHub's token-free REST API returns."""
    profile = {"login": u["login"], "type": "User", "created_at": u["createdAt"], "bio": u.get("bio"),
               "company": u.get("company"), "location": u.get("location"), "blog": u.get("websiteUrl") or "",
               "twitter_username": u.get("twitterUsername"), "hireable": u.get("isHireable"),
               "public_repos": u["allRepos"]["totalCount"], "public_gists": u["gists"]["totalCount"],
               "followers": u["followers"]["totalCount"], "following": u["following"]["totalCount"]}
    repos = [{"name": r["name"], "fork": False, "stargazers_count": r["stargazerCount"],
              "description": r.get("description"), "topics": ["t"] if r["repositoryTopics"]["totalCount"] else [],
              "license": {"spdx_id": r["licenseInfo"]["spdxId"]} if r.get("licenseInfo") else None,
              "homepage": r.get("homepageUrl"), "language": (r.get("primaryLanguage") or {}).get("name"),
              "pushed_at": r["pushedAt"], "created_at": r["createdAt"]} for r in u["ownRepos"]["nodes"]]
    repos += [{"name": f"fork-{i}", "fork": True, "stargazers_count": 0, "pushed_at": None, "created_at": None}
              for i in range(u["forkRepos"]["totalCount"])]
    return profile, repos


class NoTokenFeatureParity(unittest.TestCase):
    """Token-free REST data must give the same no-token features as the GraphQL training data."""

    def test_rest_matches_graphql(self):
        data = json.loads((FIX / "graphql_users.json").read_text())
        now = datetime.fromisoformat(data["now"])
        names = MODELS["visibility_risk_model_no_token"]["features"]
        for case in data["users"]:
            u = case["user"]
            ref = audit.engineer(gh_data.parse_user(u, now))
            profile, repos = to_rest(u)
            row = audit.rest_row(profile, now)
            row.update(audit.rest_repo_features(u["login"], profile, repos, now))
            got = audit.engineer(row)
            for k in names:
                self.assertAlmostEqual(float(got[k]), float(ref[k]), places=6, msg=f"{u['login']}: {k}")


class ModelBehaviour(unittest.TestCase):
    def base(self):
        rows = json.loads((FIX / "parity_visibility_risk_model.json").read_text())
        return [r["features"] for r in rows[:100]]

    def test_more_original_work_never_raises_risk(self):
        for f in self.base():
            p_before = scorer.score(MODELS["visibility_risk_model"], f)[0]["High"]
            g = dict(f, original_repos=f["original_repos"] + 10, pct_with_license=100.0,
                     public_repos=f["public_repos"] + 10, total_projects=f["total_projects"] + 10)
            p_after = scorer.score(MODELS["visibility_risk_model"], g)[0]["High"]
            self.assertLessEqual(p_after, p_before + 1e-9)

    def test_probabilities_are_valid(self):
        for name, m in MODELS.items():
            rows = json.loads((FIX / f"parity_{name}.json").read_text())[:100]
            for r in rows:
                probs = scorer.score(m, r["features"])[0]
                self.assertTrue(all(0 <= p <= 1 for p in probs.values()))
                self.assertTrue(math.isclose(sum(probs.values()), 1, abs_tol=1e-9))

    def test_decline_threshold_applied(self):
        m = MODELS["activity_decline_model"]
        for r in json.loads((FIX / "parity_activity_decline_model.json").read_text())[:200]:
            probs, label, _ = scorer.score(m, r["features"])
            self.assertEqual(label, "At risk" if probs["At risk"] >= m["threshold"] else "Active")

    def test_explanations_add_up(self):
        """Per-feature contributions are a full decomposition of the model's log-odds."""
        m = MODELS["activity_decline_model"]
        f = json.loads((FIX / "parity_activity_decline_model.json").read_text())[0]["features"]
        probs, _, contrib = scorer.score(m, f)
        x = [scorer._f32(float(f[n])) for n in m["features"]]
        margin, _ = scorer._margin_and_contrib(m["booster"], x, len(x))
        b = m["booster"]["base_score"]
        bias = math.log(b / (1 - b)) + sum(t["expected"][0] for t in m["booster"]["trees"])
        self.assertAlmostEqual(bias + sum(contrib.values()), margin, places=6)


class EdgeCases(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((FIX / "graphql_users.json").read_text())

    def full(self, i):
        p = FIX / "_tmp_user.json"
        p.write_text(json.dumps(self.data["users"][i]["user"]))
        try:
            return run_audit(["--graphql-json", str(p)])
        finally:
            p.unlink()

    def test_brand_new_empty_account(self):
        out = self.full(0)
        self.assertEqual(out["visibility"]["level"], "High")
        self.assertEqual(out["repo_checks"]["original_repos"], 0)
        self.assertEqual(out["repo_checks"]["top_repos"], [])

    def test_output_schema_full_mode(self):
        out = self.full(1)
        for key in ("mode", "username", "actual", "visibility", "activity_trend", "activity",
                    "profile_fields", "repo_checks", "note"):
            self.assertIn(key, out)
        self.assertEqual(out["mode"], "full")
        for d in out["visibility"]["raising_risk"] + out["visibility"]["lowering_risk"]:
            self.assertEqual(set(d), {"feature", "label", "value", "controllable", "impact"})

    def test_profile_only_mode(self):
        prof = FIX / "_p.json"
        prof.write_text(json.dumps({"login": "someone", "type": "User", "created_at": "2022-01-05T00:00:00Z",
                                    "public_repos": 4, "public_gists": 0, "followers": 2, "following": 1,
                                    "bio": None, "company": None, "location": "Pune", "hireable": None}))
        try:
            out = run_audit(["--profile-json", str(prof)])
        finally:
            prof.unlink()
        self.assertTrue(out["mode"].startswith("no-token"))
        self.assertNotIn("activity_trend", out)
        self.assertIn(out["visibility"]["level"], {"High", "Medium", "Low"})

    def test_organisation_rejected(self):
        prof = FIX / "_org.json"
        prof.write_text(json.dumps({"login": "some-org", "type": "Organization", "message": "Not Found"}))
        try:
            out = run_audit(["--profile-json", str(prof)])
        finally:
            prof.unlink()
        self.assertIn("error", out)

    def test_username_cleanup(self):
        seen = []
        with mock.patch.object(audit, "find_token", return_value="t"), \
             mock.patch.object(audit, "fetch_graphql_user", side_effect=lambda u, t: seen.append(u) or
                               self.data["users"][1]["user"]):
            for raw in ("https://github.com/tashok7003", "@tashok7003", "github.com/tashok7003/", "tashok7003"):
                run_audit([raw])
        self.assertEqual(set(seen), {"tashok7003"})

    def test_legacy_visibility_flag(self):
        u = json.loads(json.dumps(self.data["users"][1]["user"]))
        u["followers"]["totalCount"] = 900                    # very visible ...
        for w in ("last90d", "last1y"):                       # ... but dormant this year
            c = u[w]
            c.update(totalCommitContributions=0, totalPullRequestContributions=0, totalIssueContributions=0,
                     totalPullRequestReviewContributions=0, totalRepositoriesWithContributedCommits=0)
            c["contributionCalendar"] = {"totalContributions": 0, "weeks": []}
        p = FIX / "_legacy.json"
        p.write_text(json.dumps(u))
        try:
            out = run_audit(["--graphql-json", str(p)])
        finally:
            p.unlink()
        self.assertEqual(out["actual"]["band"], "Low")
        if out["visibility"]["level"] != "Low":
            self.assertTrue(out["legacy_visibility"])
        self.assertFalse(self.full(1)["legacy_visibility"])   # active, correctly predicted profile

    def test_error_types(self):
        """A blocked network must not be reported as a rate limit (and vice versa)."""
        import email.message
        import urllib.error

        def http_error(code, remaining=None, body=b""):
            h = email.message.Message()
            if remaining is not None:
                h["X-RateLimit-Remaining"] = remaining
            return urllib.error.HTTPError("u", code, "x", h, io.BytesIO(body))

        cases = [(http_error(403, body=b'{"message":"sessions are bound to their configured repositories"}'), "blocked"),
                 (http_error(403, "0"), "rate_limit"), (http_error(404), "not_found"),
                 (http_error(401), "bad_token"), (urllib.error.URLError("proxy refused"), "blocked")]
        for exc, expected in cases:
            buf = io.StringIO()
            with mock.patch("urllib.request.urlopen", side_effect=exc), redirect_stdout(buf):
                with self.assertRaises(SystemExit):
                    audit._request("https://api.github.com/users/x")
            out = json.loads(buf.getvalue())
            self.assertEqual(out["error_type"], expected)
            if expected == "blocked":
                self.assertIn("works_in", out)

    def test_uncontrollable_signals_flagged(self):
        out = self.full(1)
        for d in out["visibility"]["raising_risk"]:
            if d["feature"] in ("account_age_days", "hireable"):
                self.assertFalse(d["controllable"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
