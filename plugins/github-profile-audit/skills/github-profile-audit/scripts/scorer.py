"""Dependency-free scorer for the exported XGBoost models (Python standard library only).

Each model file holds gradient-boosted trees exported from XGBoost. Predictions are
exact; per-feature contributions use path attribution (Saabas): every split on the
path from root to leaf credits the change in the tree's expected value to the split
feature, so contributions add up exactly to the model's log-odds.
"""
import json
import math
import struct
from pathlib import Path


def _f32(v):
    """Round to 32-bit float, exactly as XGBoost stores inputs and split thresholds."""
    return struct.unpack("f", struct.pack("f", v))[0]

HERE = Path(__file__).resolve().parent


def load(name):
    m = json.loads((HERE / name).read_text())
    boosters = [m["ge1"], m["ge2"]] if m["kind"] == "ordinal" else [m["booster"]]
    for b in boosters:
        for t in b["trees"]:
            t["expected"] = _expected_values(t)
            t["split_conditions"] = [_f32(c) for c in t["split_conditions"]]
    return m


def _expected_values(t):
    """Hessian-weighted mean leaf value under every node (bottom-up)."""
    left, right, val, h = t["left_children"], t["right_children"], t["split_conditions"], t["sum_hessian"]
    exp = [0.0] * len(left)

    def rec(n):
        if left[n] == -1:
            exp[n] = val[n]
            return
        rec(left[n]); rec(right[n])
        hl, hr = h[left[n]], h[right[n]]
        exp[n] = (hl * exp[left[n]] + hr * exp[right[n]]) / (hl + hr) if hl + hr > 0 else 0.0
    rec(0)
    return exp


def _margin_and_contrib(booster, x, n_features):
    """Log-odds margin and per-feature contributions for one feature vector."""
    b = booster["base_score"]
    margin = math.log(b / (1 - b)) if booster["objective"] == "binary:logistic" else b
    contrib = [0.0] * n_features
    for t in booster["trees"]:
        left, right, feat = t["left_children"], t["right_children"], t["split_indices"]
        cond, dleft, exp = t["split_conditions"], t["default_left"], t["expected"]
        n = 0
        while left[n] != -1:
            v = x[feat[n]]
            go_left = dleft[n] if v is None or v != v else v < cond[n]
            nxt = left[n] if go_left else right[n]
            contrib[feat[n]] += exp[nxt] - exp[n]
            n = nxt
        margin += cond[n]                     # leaf value
    return margin, contrib


def _sigmoid(z):
    return 1 / (1 + math.exp(-z)) if z >= 0 else math.exp(z) / (1 + math.exp(z))


def score(model, features):
    """Return (class probabilities dict, predicted class label, contributions towards risk)."""
    names = model["features"]
    x = [_f32(float(features[f])) for f in names]
    short = {int(k): v for k, v in model["class_short"].items()}
    if model["kind"] == "ordinal":
        m1, c1 = _margin_and_contrib(model["ge1"], x, len(names))
        m2, c2 = _margin_and_contrib(model["ge2"], x, len(names))
        p1 = _sigmoid(m1)
        p2 = min(_sigmoid(m2), p1)
        probs = [1 - p1, p1 - p2, p2]
        s = sum(probs)
        probs = [p / s for p in probs]
        cls = max(range(3), key=lambda i: probs[i])
        toward_risk = [-a - b for a, b in zip(c1, c2)]      # pushes towards class 0 (High risk)
    else:
        m, c = _margin_and_contrib(model["booster"], x, len(names))
        p = _sigmoid(m)                                     # P(at risk)
        probs = [p, 1 - p]
        cls = 0 if p >= model["threshold"] else 1
        toward_risk = c
    return ({short[i]: probs[i] for i in range(len(probs))}, short[cls],
            dict(zip(names, toward_risk)))
