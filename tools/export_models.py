"""Export the trained models from the ML project into the plugin's dependency-free JSON format.

Usage (developer only; needs the ML project clone with xgboost + joblib installed):
    python tools/export_models.py --ml-repo ../GitHub-Developer-Productivity-Risk-Prediction-using-Behavioral-Analytics

Source project: https://github.com/tashok7003/GitHub-Developer-Productivity-Risk-Prediction-using-Behavioral-Analytics

Live-benchmark results stored in a model file are kept only if the model itself is
unchanged (same trees). A retrained model needs a new live benchmark
(python evals/live_benchmark.py).
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "plugins/github-profile-audit/skills/github-profile-audit/scripts"
MODELS = [("visibility_risk_model", "ordinal", "reports/metrics.json"),
          ("activity_decline_model", "binary", "reports/decline/metrics.json"),
          ("visibility_risk_model_no_token", "ordinal", "reports/no_token/metrics.json")]


def booster_json(clf):
    lm = json.loads(clf.get_booster().save_raw("json"))["learner"]
    base = float(lm["learner_model_param"]["base_score"].strip("[]").split(",")[0])
    keys = ["left_children", "right_children", "split_indices", "split_conditions", "default_left", "sum_hessian"]
    return {"objective": lm["objective"]["name"], "base_score": base,
            "trees": [{k: t[k] for k in keys} for t in lm["gradient_booster"]["model"]["trees"]]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ml-repo", required=True, type=Path)
    a = ap.parse_args()
    sys.path.insert(0, str(a.ml_repo / "src"))
    import joblib
    commit = subprocess.run(["git", "-C", str(a.ml_repo), "rev-parse", "--short", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    for name, kind, report in MODELS:
        b = joblib.load(a.ml_repo / "models" / f"{name}.joblib")
        metrics = json.loads((a.ml_repo / report).read_text())
        baseline = next(v for k, v in metrics["models"].items() if k.startswith("Baseline"))
        out = {"task": b["task"], "model_name": b["model_name"], "features": b["features"],
               "target": b["target"], "class_short": {int(k): v for k, v in b["class_short"].items()},
               "test_metrics": {k: round(v, 4) for k, v in b["test_metrics"].items() if isinstance(v, float)},
               "train_rows": b["train_rows"], "baseline_accuracy": round(baseline["test_accuracy"], 4),
               "source": {"repo": "tashok7003/GitHub-Developer-Productivity-Risk-Prediction-using-Behavioral-Analytics",
                          "commit": commit, "file": f"models/{name}.joblib"}}
        m = b["model"]
        if kind == "ordinal":
            out.update(kind="ordinal", ge1=booster_json(m.ge1_), ge2=booster_json(m.ge2_))
        else:
            out.update(kind="binary_at_risk", threshold=round(float(b["threshold"]), 6), booster=booster_json(m.model))
        path = OUT / f"{name}.json"
        if path.exists():
            old = json.loads(path.read_text())
            trees = lambda d: json.dumps([d.get(k) for k in ("ge1", "ge2", "booster")], sort_keys=True)
            if old.get("live_benchmark") and trees(old) == trees(out):
                out["live_benchmark"] = old["live_benchmark"]
        path.write_text(json.dumps(out, separators=(",", ":")))
        print(f"exported {name} ({b['model_name']}) from commit {commit}")


if __name__ == "__main__":
    main()
