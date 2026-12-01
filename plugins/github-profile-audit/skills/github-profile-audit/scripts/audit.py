#!/usr/bin/env python3
"""GitHub Profile Visibility Audit (Python 3.8+, standard library only, nothing to install).

Usage:
    python3 scripts/audit.py <username>                 # full audit (needs a GitHub token)
    python3 scripts/audit.py <username> --no-token      # no-token audit (profile + repositories)
    python3 scripts/audit.py --graphql-json user.json   # offline: saved GraphQL user object
    python3 scripts/audit.py --profile-json p.json --repos-json r.json     # offline, no-token mode

Token lookup order: GITHUB_TOKEN, GH_TOKEN, then `gh auth token` (GitHub CLI).
A classic token with NO scopes is enough (github.com/settings/tokens).

Network: only api.github.com (read-only). Prints one JSON object to stdout.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gh_data  # noqa: E402
import scorer  # noqa: E402
from paste import AuditError, api_urls, parse_paste  # noqa: E402

LABELS = {
    "repos_per_year": "Public repos created per year", "following": "Developers followed",
    "account_age_days": "Account age (days)", "account_age_at_cutoff": "Account age a year ago (days)",
    "public_gists": "Public gists", "has_company": "Company field filled",
    "repo_gist_ratio": "Repos-to-gists mix", "total_projects": "Total public projects",
    "has_bio": "Bio present", "public_repos": "Public repos",
    "profile_completeness": "Profile completeness (bio, company, location, hireable)",
    "hireable": "Marked hireable", "bio_length": "Bio length (characters)",
    "project_density": "Projects per day of account age", "has_location": "Location field filled",
    "original_repos": "Original (non-fork) repos", "fork_pct": "Share of repos that are forks (%)",
    "pct_with_description": "Original repos with a description (%)",
    "pct_with_topics": "Original repos with topics (%)",
    "pct_with_license": "Original repos with a license (%)",
    "pct_with_homepage": "Original repos with a demo/homepage link (%)",
    "n_languages": "Languages used", "days_since_last_push": "Days since last push",
    "repos_created_1y": "Repos created in the last year", "pinned_repos": "Pinned repos",
    "has_profile_readme": "Profile README present", "has_blog": "Website/blog link",
    "has_twitter": "X/Twitter linked",
}
_ACT = {"commits": "Commits", "prs": "Pull requests", "issues": "Issues opened",
        "reviews": "PR reviews", "repos_contributed": "Repos committed to",
        "private_contribs": "Private contributions", "contributions": "Total contributions",
        "active_days": "Active days", "longest_streak": "Longest daily streak"}
for _k, _v in _ACT.items():
    LABELS[f"{_k}_90d"] = f"{_v} (last 90 days)"
    LABELS[f"{_k}_1y"] = f"{_v} (last year)"
    LABELS[f"{_k}_prev_1y"] = f"{_v} (previous year)"

HOW_TO_READ = (
    "raising_risk / lowering_risk compare this profile with the average developer in the training data: a "
    "signal raises risk when its value is worse than typical for visible developers (e.g. fewer original "
    "repos, fewer active days, a lower license share). For repo counts, activity and repo hygiene, more "
    "never raises risk, so a count listed as raising risk means 'too few'. Do not invent other reasons. "
    "Use repo_checks.missing_counts for totals (name lists are capped). Signals with controllable=false "
    "(account age, hireable flag, repos-to-gists mix) are context only: never suggest changing them. "
    "The activity-trend model uses ONLY the previous year's activity (the *_prev_1y signals) plus stable "
    "profile facts: explain its result with activity_trend's own drivers, never with this year's numbers "
    "or the change between years.")


# Signals a developer can change (the rest, e.g. account age, are context only).
FIXED = {"account_age_days", "account_age_at_cutoff", "repo_gist_ratio", "hireable"}


# ---------------------------------------------------------------- GitHub access
def find_token() -> str | None:
    for var in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(var):
            return os.environ[var].strip()
    if shutil.which("gh"):
        try:
            out = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=10)
            if out.returncode == 0 and out.stdout.strip():
                return out.stdout.strip()
        except Exception:
            pass
    return None


def _request(url, token=None, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "github-profile-visibility-audit",
        **({"Content-Type": "application/json"} if body else {})})
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:500]
        except Exception:
            pass
        if e.code in (403, 429) and (e.headers.get("X-RateLimit-Remaining") == "0" or "rate limit" in body.lower()):
            raise AuditError("GitHub rate limit reached; set GITHUB_TOKEN or retry after the limit resets",
                             "rate_limit")
        if e.code == 401:
            raise AuditError("GitHub token is invalid or expired", "bad_token")
        if e.code == 404:
            raise AuditError("user not found", "not_found")
        if e.code in (403, 407):
            raise AuditError("this environment blocks access to GitHub user data (a network or proxy "
                             "policy, not a GitHub limit)", "blocked", body)
        raise AuditError(f"GitHub API error {e.code}", "http_error", body)
    except urllib.error.URLError as e:
        raise AuditError(f"could not reach api.github.com ({e.reason})", "blocked")
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise AuditError("api.github.com returned something that isn't JSON (a proxy or captive "
                         "portal page?)", "blocked")


def fetch_graphql_user(login: str, token: str) -> dict:
    now = datetime.now(timezone.utc)
    iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
    variables = {"login": login, "now": iso(now), "y1": iso(now - timedelta(days=364)),
                 "y2": iso(now - timedelta(days=728)), "q": iso(now - timedelta(days=90))}
    body = _request("https://api.github.com/graphql", token,
                    {"query": gh_data.USER_QUERY, "variables": variables})
    user = (body.get("data") or {}).get("user")
    if user is None:
        errs = "; ".join(e.get("message", "") for e in body.get("errors", []))
        if any(e.get("type") == "NOT_FOUND" for e in body.get("errors", [])) or "Could not resolve" in errs:
            raise AuditError(f"user '{login}' not found, or it is an organization/bot account", "not_found")
        raise AuditError(f"GitHub GraphQL returned no data: {errs}".strip(), "http_error")
    return user


CONNECTOR_URL = "https://github-profile-audit.onrender.com/mcp"
WHERE_IT_WORKS = [
    "Easiest, full audit with activity trend, no setup: a normal Claude chat (claude.ai web, desktop or "
    "mobile, not Claude Code) with the GitHub Profile Audit connector. Add it once under Customize -> "
    "Connectors -> Add custom connector with the URL " + CONNECTOR_URL + ", then ask in any chat",
    "Here, in paste mode: the user opens two public api.github.com links in a browser and pastes the text",
    "Claude Code on your own computer (terminal or desktop app), with or without GITHUB_TOKEN",
    "The Claude app (claude.ai / desktop / mobile) with this skill uploaded, code execution on, "
    "and api.github.com allowed in the code-execution network settings",
]


def fail(msg: str, kind: str = "error", detail: str = "", login: str | None = None):
    out = {"error": msg, "error_type": kind}
    if kind == "blocked":
        out["detail"] = detail.strip()[:300]
        out["works_in"] = WHERE_IT_WORKS
        if login:
            out["paste_mode"] = {
                "how": "Ask the user to open these public links in their own browser (no login needed), "
                       "copy each page's full text, and paste it. Save it to a file and run: "
                       "audit.py --paste <file>",
                "urls": api_urls(login)}
        out["note"] = ("Cloud sandboxes such as Claude Code on the web only allow GitHub data for the "
                       "repositories attached to the session. Never estimate an audit from web summaries "
                       "or memory: the models need exact inputs.")
    print(json.dumps(out, indent=2))
    sys.exit(1)


# ---------------------------------------------------------------- features (same as training)
def engineer(row: dict) -> dict:
    f = dict(row)
    for k in ("public_repos", "public_gists", "account_age_days", "following", "bio_length", "hireable"):
        f[k] = float(f.get(k) or 0)
    for src, flag in (("company", "has_company"), ("location", "has_location"),
                      ("blog", "has_blog"), ("twitter_username", "has_twitter")):
        if flag not in f:
            f[flag] = int(bool(str(f.get(src) or "").strip()))
    f["total_projects"] = f["public_repos"] + f["public_gists"]
    f["project_density"] = f["total_projects"] / (f["account_age_days"] + 1)
    f["repo_gist_ratio"] = f["public_repos"] / (f["public_gists"] + 1)
    f["repos_per_year"] = f["public_repos"] / (f["account_age_days"] / 365 + 1)
    f["has_bio"] = int(f["bio_length"] > 0)
    f["profile_completeness"] = f["has_bio"] + f["has_company"] + f["has_location"] + f["hireable"]
    f["account_age_at_cutoff"] = max(f["account_age_days"] - 364, 0)
    return f


def rest_row(profile: dict, now: datetime) -> dict:
    created = datetime.fromisoformat(profile["created_at"].replace("Z", "+00:00"))
    return {"public_repos": profile.get("public_repos") or 0, "public_gists": profile.get("public_gists") or 0,
            "following": profile.get("following") or 0, "account_age_days": max((now - created).days, 0),
            "bio_length": len(profile.get("bio") or ""), "hireable": int(bool(profile.get("hireable"))),
            "company": profile.get("company"), "location": profile.get("location"),
            "blog": profile.get("blog"), "twitter_username": profile.get("twitter_username")}


def rest_repo_features(login: str, profile: dict, repos: list, now: datetime) -> dict:
    """Repository signals from the token-free REST repo list, defined exactly as in training
    (gh_data.parse_user): percentages over the top-100 original repos by stars."""
    ts = lambda v: datetime.fromisoformat(v.replace("Z", "+00:00"))
    own_all = [r for r in repos if not r.get("fork")]
    forks = len(repos) - len(own_all)
    total = max(profile.get("public_repos") or 0, len(repos))
    if len(repos) < total and repos:                 # >300 repos: extrapolate the counts
        original = round(len(own_all) / len(repos) * total)
        forks = total - original
    else:
        original = len(own_all)
    own = sorted(own_all, key=lambda r: r.get("stargazers_count", 0), reverse=True)[:100]
    n = len(own)
    pct = lambda ok: round(100.0 * sum(1 for r in own if ok(r)) / n, 2) if n else 0.0
    pushes = [ts(r["pushed_at"]) for r in own if r.get("pushed_at")]
    return {
        "original_repos": original,
        "fork_pct": round(100.0 * forks / total, 2) if total else 0.0,
        "pct_with_description": pct(lambda r: r.get("description")),
        "pct_with_topics": pct(lambda r: r.get("topics")),
        "pct_with_license": pct(lambda r: r.get("license")),
        "pct_with_homepage": pct(lambda r: r.get("homepage")),
        "n_languages": len(Counter(r["language"] for r in own if r.get("language"))),
        "days_since_last_push": (now - max(pushes)).days if pushes else 9999,
        "repos_created_1y": sum(1 for r in own if r.get("created_at") and (now - ts(r["created_at"])).days <= 364),
        "has_profile_readme": int(any(r.get("name", "").lower() == login.lower() for r in repos)),
    }


def fetch_rest_repos(login: str, max_pages: int = 3) -> list:
    repos = []
    for page in range(1, max_pages + 1):
        batch = _request(f"https://api.github.com/users/{login}/repos?per_page=100&type=owner&page={page}")
        repos.extend(batch)
        if len(batch) < 100:
            break
    return repos


# ---------------------------------------------------------------- repo checks
def repo_checks_graphql(user: dict) -> dict:
    own = user["ownRepos"]["nodes"]
    return _checks(user["login"], [{
        "name": r["name"], "stars": r["stargazerCount"], "description": r.get("description"),
        "license": bool(r.get("licenseInfo")), "topics": r["repositoryTopics"]["totalCount"] > 0,
        "homepage": bool(r.get("homepageUrl")),
        "language": (r.get("primaryLanguage") or {}).get("name")} for r in own],
        forks=user["forkRepos"]["totalCount"], total=user["allRepos"]["totalCount"],
        pinned=user["pinnedItems"]["totalCount"], readme=user.get("profileReadme") is not None)


def repo_checks_rest(login: str, repos: list) -> dict:
    own = [r for r in repos if not r.get("fork")]
    return _checks(login, [{
        "name": r["name"], "stars": r.get("stargazers_count", 0), "description": r.get("description"),
        "license": bool(r.get("license")), "topics": bool(r.get("topics")), "homepage": bool(r.get("homepage")),
        "language": r.get("language")} for r in own],
        forks=len(repos) - len(own), total=len(repos), pinned=None,
        readme=any(r.get("name", "").lower() == login.lower() for r in repos))


def _checks(login, own, forks, total, pinned, readme):
    own = sorted(own, key=lambda r: r["stars"], reverse=True)
    checked = [r for r in own if r["name"].lower() != login.lower()]     # the profile-README repo is exempt
    missing = {key: [r["name"] for r in checked if not r[key]]
               for key in ("description", "license", "topics", "homepage")}
    names = {"description": "description", "license": "license", "topics": "topics", "homepage": "demo_link"}
    out = {
        "original_repos": len(own), "fork_repos": forks,
        "forks_pct": round(100 * forks / total) if total else 0,
        "total_stars": sum(r["stars"] for r in own),
        "pinned_repos": pinned, "has_profile_readme": readme,
        "top_languages": [l for l, _ in Counter(r["language"] for r in own if r["language"]).most_common(5)],
        "repos_checked": len(checked),
        # exact totals: always use these for counts; the name lists below are capped at 25
        "missing_counts": {names[k]: len(v) for k, v in missing.items()},
    }
    for k, v in missing.items():
        out[f"repos_missing_{names[k]}"] = v[:25]
    out["top_repos"] = [{k: r[k] for k in ("name", "stars", "description")} for r in own[:5]]
    return out


# ---------------------------------------------------------------- report
def explain(model, feats: dict, k: int = 5):
    probs, label, push = scorer.score(model, feats)
    ranked = sorted(push.items(), key=lambda kv: kv[1], reverse=True)
    item = lambda n: {"feature": n, "label": LABELS.get(n, n), "value": round(float(feats[n]), 2),
                      "controllable": n not in FIXED, "impact": round(push[n], 3)}
    return {
        "level": label,
        "probabilities": {c: round(p, 3) for c, p in probs.items()},
        "raising_risk": [item(n) for n, v in ranked if v > 0.02][:k],
        "lowering_risk": [item(n) for n, v in reversed(ranked) if v < -0.02][:k],
    }


def band(followers, stars):
    if followers >= 100 or (stars is not None and stars >= 100):
        return "Low"
    if followers < 20 and (stars is None or stars < 10):
        return "High"
    return "Medium"


def model_card(m):
    t = m["test_metrics"]
    if m["kind"] == "binary_at_risk":
        return {"model": m["model_name"], "trained_on": f"{m['train_rows']:,} developers",
                "at_risk_recall": t["test_recall_at_risk"], "at_risk_precision": t["test_precision_at_risk"],
                "base_rate": t["at_risk_rate"], "roc_auc": t["test_roc_auc"]}
    card = {"model": m["model_name"], "trained_on": f"{m['train_rows']:,} developers",
            "test_accuracy": t["test_accuracy"], "baseline_accuracy": m["baseline_accuracy"],
            "roc_auc": t["test_roc_auc_ovr"], "target": m["target"]}
    if m.get("live_benchmark"):
        lb = m["live_benchmark"]
        card["live_accuracy_fresh_developers"] = lb["accuracy"]
        card["live_baseline"] = lb["majority_baseline"]
    return card


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("username", nargs="?")
    ap.add_argument("--no-token", action="store_true", help="no-token audit (profile + repositories)")
    ap.add_argument("--paste", help="file (or - for stdin) with API responses the user copied from a browser")
    ap.add_argument("--graphql-json")
    ap.add_argument("--profile-json")
    ap.add_argument("--repos-json")
    a = ap.parse_args()
    if a.username is not None:
        a.username = clean_username(a.username)
    elif not (a.paste or a.graphql_json or a.profile_json):
        fail("give a GitHub username (or --paste FILE with copied API responses)", "bad_input")
    try:
        out = run(a)
    except AuditError as e:
        fail(e.message, e.kind, e.detail, a.username)
    print(json.dumps(out, indent=2))


def clean_username(raw: str) -> str:
    try:
        return clean_username_or_raise(raw)
    except AuditError as e:
        fail(e.message, e.kind)


def audit_user(username: str, no_token: bool = False) -> dict:
    """Audit one GitHub username and return the result dict (raises AuditError).

    Used by the remote connector server; the CLI goes through main()."""
    from types import SimpleNamespace
    return run(SimpleNamespace(username=clean_username_or_raise(username), no_token=no_token,
                               paste=None, graphql_json=None, profile_json=None, repos_json=None))


def clean_username_or_raise(raw: str) -> str:
    u = (raw or "").strip().strip("/").split("?")[0].split("#")[0]
    u = u.split("github.com/")[-1].split("/")[0].lstrip("@").strip()
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", u):
        raise AuditError(f"'{raw}' is not a valid GitHub username", "bad_input")
    return u


def run(a) -> dict:
    now = datetime.now(timezone.utc)
    user = profile = repos = None
    notes = []
    if a.graphql_json:
        user = json.loads(Path(a.graphql_json).read_text(encoding="utf-8"))
    elif a.paste or a.profile_json:
        if a.paste:
            text = sys.stdin.read() if a.paste == "-" else Path(a.paste).read_text(encoding="utf-8", errors="replace")
        else:
            text = Path(a.profile_json).read_text(encoding="utf-8", errors="replace")
            if a.repos_json:
                text += "\n" + Path(a.repos_json).read_text(encoding="utf-8", errors="replace")
        profile, repos, warn = parse_paste(text, a.username)
        notes += warn
        notes.append("data pasted by the user from GitHub's public API")
    elif a.username:
        token = None if a.no_token else find_token()
        if token:
            try:
                user = fetch_graphql_user(a.username, token)
            except AuditError as e:
                if e.kind == "not_found":                  # GraphQL can't tell orgs from missing users
                    owner = _request(f"https://api.github.com/users/{a.username}")   # 404 -> not_found
                    if owner.get("type") != "User":
                        raise AuditError(f"@{owner.get('login', a.username)} is an organization "
                                         f"({owner.get('type')}) account, not a developer profile; "
                                         "the audit only applies to individual developers", "not_a_user")
                    raise
                if e.kind == "bad_input":
                    raise
                notes.append(f"full mode unavailable ({e.message}); fell back to no-token mode")
        if user is None:
            profile = _request(f"https://api.github.com/users/{a.username}")
            if profile.get("type") != "User":
                raise AuditError("this is an organization or bot account, not a developer profile", "not_a_user")
            repos = fetch_rest_repos(profile["login"])
    else:
        raise AuditError("give a GitHub username (or --paste FILE)", "bad_input")

    if user is not None:                                   # full mode: v3 models
        row = gh_data.parse_user(user, now)
        feats = engineer(row)
        vis_model, dec_model = scorer.load("visibility_risk_model.json"), scorer.load("activity_decline_model.json")
        out = {
            "mode": "full",
            "username": user["login"],
            "actual": {"followers": row["followers"], "total_stars": row["total_stars"],
                       "band": band(row["followers"], row["total_stars"])},
            "visibility": {**explain(vis_model, feats), "model": model_card(vis_model)},
            "activity_trend": {**explain(dec_model, feats), "model": model_card(dec_model)},
            "activity": {k: row[k] for k in ("commits_1y", "prs_1y", "issues_1y", "reviews_1y",
                                             "active_days_1y", "longest_streak_1y", "contributions_1y",
                                             "contributions_prev_1y", "active_days_90d", "days_since_last_push")},
            "profile_fields": {"bio": user.get("bio"), "company": user.get("company"),
                               "location": user.get("location"), "website": user.get("websiteUrl"),
                               "twitter": user.get("twitterUsername"), "hireable": user.get("isHireable")},
            "repo_checks": repo_checks_graphql(user),
        }
        rank = {"High": 0, "Medium": 1, "Low": 2}
        out["legacy_visibility"] = bool(rank[out["actual"]["band"]] > rank[out["visibility"]["level"]]
                                        and row["contributions_1y"] < 10)
    else:                                                  # no-token mode: profile + repository signals
        if "created_at" not in profile:
            raise AuditError(f"not a GitHub user profile: {profile.get('message', '')}", "not_a_user")
        row = rest_row(profile, now)
        row.update(rest_repo_features(profile["login"], profile, repos or [], now))
        feats = engineer(row)
        model = scorer.load("visibility_risk_model_no_token.json")
        checks = repo_checks_rest(profile["login"], repos) if repos is not None else None
        stars = checks["total_stars"] if checks else None
        out = {
            "mode": "no-token (profile + repositories; activity data and the activity-trend model need a token)",
            "username": profile["login"],
            "actual": {"followers": profile.get("followers", 0), "total_stars": stars,
                       "band": band(profile.get("followers", 0), stars)},
            "visibility": {**explain(model, feats), "model": model_card(model)},
            "profile_fields": {"bio": profile.get("bio"), "company": profile.get("company"),
                               "location": profile.get("location"), "website": profile.get("blog"),
                               "twitter": profile.get("twitter_username"), "hireable": profile.get("hireable")},
            "repo_checks": checks,
        }
    if notes:
        out["warnings"] = notes
    out["how_to_read"] = HOW_TO_READ
    out["note"] = ("Followers and stars are never model inputs; predictions come from activity and "
                   "profile signals. Associations from 20,934 developers, not guarantees.")
    return out


if __name__ == "__main__":
    main()
