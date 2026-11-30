"""Build the offline evaluation fixtures from the ML project (developer only).

Writes evals/fixtures/:
  parity_<model>.json   feature rows sampled from the real training data, with the
                        probabilities and labels the original XGBoost models give
  graphql_users.json    GraphQL-shaped test profiles with the features that the ML
                        project's own feature code computes for them

Usage: python tools/build_fixtures.py --ml-repo <path to ML project clone>
"""
import argparse
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "evals" / "fixtures"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ml-repo", required=True, type=Path)
    ap.add_argument("--rows", type=int, default=500)
    a = ap.parse_args()
    sys.path[:0] = [str(a.ml_repo / "src"), str(a.ml_repo / "tests")]
    import joblib
    import pandas as pd
    from features import engineer, from_graphql_user
    from fake_github import fake_user          # test-profile builder from the ML project's test suite

    FIX.mkdir(parents=True, exist_ok=True)
    v3 = engineer(pd.read_csv(a.ml_repo / "dataset/developers_v3.csv"))
    v2 = engineer(pd.read_csv(a.ml_repo / "dataset/developers_features_engineered.csv"))
    for name, data in [("visibility_risk_model", v3), ("activity_decline_model", v3), ("visibility_risk_model_v2", v2)]:
        b = joblib.load(a.ml_repo / "models" / f"{name}.joblib")
        X = data[b["features"]].sample(a.rows, random_state=42)
        P = b["model"].predict_proba(X)
        y = b["model"].predict(X)
        rows = [{"features": {k: float(v) for k, v in r.items()},
                 "expected_probabilities": {b["class_short"][i]: float(p[i]) for i in range(len(p))},
                 "expected_label": b["class_short"][int(lab)]}
                for r, p, lab in zip(X.to_dict("records"), P, y)]
        (FIX / f"parity_{name}.json").write_text(json.dumps(rows))
        print(f"parity_{name}.json: {len(rows)} rows")

    random.seed(11)
    now = datetime(2026, 11, 30, tzinfo=timezone.utc)
    vis = joblib.load(a.ml_repo / "models/visibility_risk_model.joblib")
    dec = joblib.load(a.ml_repo / "models/activity_decline_model.joblib")
    users = []
    specs = [dict(followers=0, stars=(), forks=0, active_prev=0, active_now=0, age_days=30, bio=""),  # brand-new, empty
             dict(followers=3, stars=(4, 0, 0), forks=0, active_prev=6, active_now=5, age_days=1249, bio="x" * 143)]
    specs += [dict(followers=random.randint(0, 900), stars=tuple(random.randint(0, 150) for _ in range(random.randint(0, 9))),
                   forks=random.randint(0, 8), active_prev=random.randint(0, 300), active_now=random.randint(0, 300),
                   age_days=random.randint(60, 6000), bio="x" * random.randint(0, 160)) for _ in range(48)]
    for i, s in enumerate(specs):
        u = fake_user(f"fixture-user-{i}", now=now, **s)
        f = from_graphql_user(u, now)
        users.append({"user": u,
                      "expected_features": {c: float(f[c].iloc[0]) for c in vis["features"] + dec["features"]},
                      "expected_visibility": vis["class_short"][int(vis["model"].predict(f[vis["features"]])[0])],
                      "expected_trend": dec["class_short"][int(dec["model"].predict(f[dec["features"]])[0])]})
    (FIX / "graphql_users.json").write_text(json.dumps({"now": now.isoformat(), "users": users}))
    print(f"graphql_users.json: {len(users)} profiles")


if __name__ == "__main__":
    main()
