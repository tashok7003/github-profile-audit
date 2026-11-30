"""Live benchmark: how well does the agent predict visibility for developers it has never seen?

Samples fresh GitHub users (balanced across follower ranges, random account-creation
dates), runs the same pipeline as the agent, and compares the predicted visibility
band with the developer's real band (followers + stars). Standard library only.

Usage (needs a GitHub token, no scopes):
    export GITHUB_TOKEN=ghp_xxx                 # PowerShell: $env:GITHUB_TOKEN="ghp_xxx"
    python evals/live_benchmark.py --per-stratum 50
    python evals/live_benchmark.py --usernames my_list.txt
    python evals/live_benchmark.py --per-stratum 50 --exclude path/to/training/usernames.txt

Writes evals/results/live_benchmark_<date>.md and .json.
Takes about 5-10 minutes for 150 developers (GitHub search allows 30 queries/minute).

Note: the activity-trend model predicts *next year's* activity, so it can't be checked
live today; its evaluation is the held-out test in the ML project. Usernames are not
written to the results files.
"""
import argparse
import json
import random
import sys
import urllib.request
import time
import urllib.parse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "plugins/github-profile-audit/skills/github-profile-audit/scripts"))
import audit  # noqa: E402
import gh_data  # noqa: E402
import scorer  # noqa: E402

STRATA = {"0-19 followers": "followers:0..19", "20-99 followers": "followers:20..99",
          "100+ followers": "followers:100..5000"}
BANDS = ["High", "Medium", "Low"]


def search_users(token, query, page):
    q = urllib.parse.quote(query)
    url = f"https://api.github.com/search/users?q={q}&per_page=30&page={page}"
    return [u["login"] for u in audit._request(url, token).get("items", []) if u.get("type") == "User"]


def sample(token, per_stratum, exclude, seed):
    rnd = random.Random(seed)
    picked = {}
    for name, filt in STRATA.items():
        got, tries = [], 0
        while len(got) < per_stratum and tries < per_stratum * 3:
            tries += 1
            day = date(2010, 1, 1) + timedelta(days=rnd.randrange((date(2025, 6, 1) - date(2010, 1, 1)).days))
            window = f"created:{day}..{day + timedelta(days=30)}"
            logins = search_users(token, f"type:user repos:>=1 {filt} {window}", rnd.randint(1, 3))
            time.sleep(2.2)                                   # search API: 30 requests/minute
            rnd.shuffle(logins)
            for login in logins[:3]:
                if login not in exclude and login not in picked and len(got) < per_stratum:
                    got.append(login); picked[login] = name
        print(f"  sampled {len(got)} users with {name}", flush=True)
    return picked


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--per-stratum", type=int, default=50)
    ap.add_argument("--usernames", type=Path, help="evaluate these usernames instead of sampling")
    ap.add_argument("--exclude", type=Path, help="usernames to skip, e.g. the training set")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    token = audit.find_token()
    if not token:
        sys.exit("Set GITHUB_TOKEN (github.com/settings/tokens, classic, no scopes).")

    exclude = set(a.exclude.read_text().split()) if a.exclude else set()
    if a.usernames:
        users = {u: "given" for u in a.usernames.read_text().split() if u not in exclude}
    else:
        print("Sampling fresh developers ...", flush=True)
        users = sample(token, a.per_stratum, exclude, a.seed)

    model = scorer.load("visibility_risk_model.json")
    no_token = scorer.load("visibility_risk_model_no_token.json")   # same features, minus token-only ones
    rows, errors, t0 = [], 0, time.time()
    for i, login in enumerate(users, 1):
        try:
            u = _fetch(login, token)
            row = gh_data.parse_user(u)
            feats = audit.engineer(row)
            probs, label, _ = scorer.score(model, feats)
            label_nt = scorer.score(no_token, feats)[1]
            rows.append({"login": login, "stratum": users[login], "followers": row["followers"],
                         "total_stars": row["total_stars"], "actual": audit.band(row["followers"], row["total_stars"]),
                         "predicted": label, "predicted_no_token": label_nt,
                         "probabilities": {k: round(v, 3) for k, v in probs.items()},
                         "contributions_1y": row["contributions_1y"]})
        except Exception as e:                                   # deleted/renamed/org accounts
            errors += 1
            print(f"  skip {login}: {e}", flush=True)
        if i % 25 == 0:
            print(f"  scored {i}/{len(users)}", flush=True)

    report(rows, errors, time.time() - t0, model, a, no_token)


def _fetch(login, token):
    """Like audit.fetch_graphql_user, but raises instead of exiting so one bad account doesn't stop the run."""
    now = datetime.now(timezone.utc)
    iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
    body = {"query": gh_data.USER_QUERY,
            "variables": {"login": login, "now": iso(now), "y1": iso(now - timedelta(days=364)),
                          "y2": iso(now - timedelta(days=728)), "q": iso(now - timedelta(days=90))}}
    req = urllib.request.Request("https://api.github.com/graphql", data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                          "User-Agent": "github-profile-audit-benchmark"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = json.load(r)
    user = (data.get("data") or {}).get("user")
    if user is None:
        raise ValueError("not a user (deleted, renamed or organization)")
    return user


def report(rows, errors, secs, model, a, no_token=None):
    n = len(rows)
    if not n:
        sys.exit("No developers could be scored.")
    acc = sum(r["actual"] == r["predicted"] for r in rows) / n
    cm = Counter((r["actual"], r["predicted"]) for r in rows)
    support = {b: sum(cm[(b, p)] for p in BANDS) for b in BANDS}
    per_class = {b: cm[(b, b)] / support[b] if support[b] else float("nan") for b in BANDS}
    present = [b for b in BANDS if support[b]]
    balanced = sum(per_class[b] for b in present) / len(present)
    far_off = (cm[("High", "Low")] + cm[("Low", "High")]) / n
    majority = max(Counter(r["actual"] for r in rows).values()) / n
    acc_nt = sum(r["actual"] == r.get("predicted_no_token") for r in rows) / n if no_token else None
    out_dir = HERE / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = date.today().isoformat()
    lines = [
        f"# Live benchmark: {stamp}",
        "",
        f"- Developers scored: **{n}** (skipped {errors}: deleted, renamed or organization accounts)",
        f"- Sampling: {'given username list' if a.usernames else f'random GitHub users, {a.per_stratum} per follower range, random creation dates 2010-2025'}",
        f"- Model: {model['model_name']} (test accuracy on its own test set: {model['test_metrics']['test_accuracy']:.1%})",
        "",
        "| Metric | Live result |",
        "|---|---|",
        f"| Accuracy (3 classes) | **{acc:.1%}** |",
        f"| Balanced accuracy (mean per-class recall) | **{balanced:.1%}** |",
        f"| Majority-class baseline on this sample | {majority:.1%} |",
        f"| Severe errors (High predicted Low, or Low predicted High) | {far_off:.1%} |",
        *([f"| No-token mode accuracy (profile + repositories only) | **{acc_nt:.1%}** |"] if no_token else []),
        "",
        "**Confusion matrix** (rows = actual band, columns = predicted)",
        "",
        "| actual \\ predicted | High | Medium | Low | recall |",
        "|---|---|---|---|---|",
        *[f"| **{b}** | {cm[(b, 'High')]} | {cm[(b, 'Medium')]} | {cm[(b, 'Low')]} | {per_class[b]:.0%} |" if support[b] else f"| **{b}** | 0 | 0 | 0 | n/a |" for b in BANDS],
        "",
        f"Runtime: {secs / 60:.1f} min. Raw results: `live_benchmark_{stamp}.json`.",
    ]
    (out_dir / f"live_benchmark_{stamp}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out_dir / f"live_benchmark_{stamp}.json").write_text(json.dumps(
        {"date": stamp, "accuracy": acc, "no_token_accuracy": acc_nt, "balanced_accuracy": balanced, "majority_baseline": majority,
         "severe_error_rate": far_off, "n": n, "skipped": errors,
         "rows": [{k: v for k, v in r.items() if k != "login"} for r in rows]}, indent=1), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
