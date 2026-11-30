# Methodology

Source project: https://github.com/tashok7003/GitHub-Developer-Productivity-Risk-Prediction-using-Behavioral-Analytics

## Data
- **20,934 GitHub developers**, collected 29–30 Nov 2026 through the GitHub GraphQL API.
- Sampled from contributors of TensorFlow, PyTorch, VS Code, React, Go, Rust, Kubernetes and Spark, expanded breadth-first. The sample is more active than the average GitHub user.
- Per developer:
  - profile;
  - up to 100 original repos (stars, forks, descriptions, topics, licenses, demo links, languages, last push, pinned repos, profile README);
  - commits, PRs, issues, reviews, repos contributed to, private contributions, active days and longest streak for the last 90 days, the last year, and the year before.

## Visibility risk
- **Target:** High = <20 followers **and** <10 stars (27.8%) · Low = 100+ followers **or** 100+ stars (41.0%) · Medium = rest (31.2%).
- **Inputs:** 54 profile, repository and activity signals. Followers, stars and forks received are excluded (leakage guard, enforced in training and tests).
- **Model:** ordinal, monotonic XGBoost. Two binary models for P(≥ Medium) and P(≥ Low), with monotonic constraints so that more repos, commits, PRs, licenses and so on can only lower risk.
- **Test results** (4,187 developers): accuracy **0.688** (majority baseline 0.410), macro-F1 0.684, ROC-AUC 0.853.
  - Per-class F1: High 0.74, Medium 0.54, Low 0.77.
  - Plain XGBoost scored 0.696 but produced contradictory explanations, so it was kept as a benchmark only.

### Live benchmark on fresh developers (30 Nov 2026)
- **Sample:** 150 random GitHub users the model has never seen: 50 each with 0–19, 20–99 and 100+ followers, random account-creation dates 2010–2025, all training users excluded.

| Metric | Result |
|---|---|
| Accuracy (3 classes) | **59.3%** (majority baseline on this sample 49.3%) |
| Balanced accuracy | **58.3%** (chance 33.3%) |
| Per-class recall | High 55% · Medium 58% · Low 62% |
| Severe errors (High ↔ Low) | **6.7%** |

- **Gap vs test set:** −9.5 points. The training data came from contributors to large open-source projects, who are more active than the average GitHub user.
- **Biggest misses** (actually Low risk, predicted High; 10 cases):
  - 4 had **zero contributions in the last year** despite past popularity ("legacy visibility");
  - most others combined high reach with little public activity.
- Stars are deliberately not an input, so visibility that comes from one old or viral repo can't be predicted from current activity.
- **Next:** retrain with a sample that includes random GitHub users, and re-run this benchmark.

## Activity trend (decline risk)
- **Eligible:** 15,450 developers with 10+ contributions in the previous year.
- **Target:** at risk = this year's contributions are below 50% of last year's (17.9%).
- **Inputs:** only previous-year activity and stable profile facts (17 signals). Nothing from the outcome year is used.
- **Model:** class-weighted XGBoost. The decision threshold (0.49) was tuned on out-of-fold training predictions.
- **Test results** (3,090 developers): at-risk recall **0.63**, precision **0.27** (base rate 0.18), PR-AUC 0.29, ROC-AUC 0.68. That's a moderate early-warning signal.
- A 3-class version (Inactive / Declining / Active) was rejected: with only 2% Inactive, every model predicted "Active" for everyone.

## No-token mode
- **Model:** monotonic ordinal XGBoost on **26 signals** that GitHub's REST API returns without a token: 14 profile signals plus 12 repository signals (no pinned repos, no contribution activity).
- **Training:** the same 20,934 developers and the same followers + stars target as the full model.
- **Test results:** accuracy **0.664** (baseline 0.410), macro-F1 0.658, ROC-AUC 0.840. That's 2.4 points below full mode (0.688), and 3.7 points above a profile-only model on the same data (0.627).
- **Parity:** repository signals are computed from the REST repo list exactly as from GraphQL in training (tested on 50 profiles).

## Explanations
Per-feature contributions use path attribution on the exported trees: every split on the path from root to leaf credits the change in expected log-odds to its feature. They add up exactly to the model's output, and they correlate 0.96–0.99 with TreeSHAP. The bundled scorer reproduces XGBoost's predictions exactly (verified on 62,868 rows).

## Limitations
- Associations from a snapshot, not causal effects.
- Public signals only. Private work is visible only through the private-contribution count.
- Medium visibility (20–99 followers) is the hardest class to separate.
- The activity trend uses yearly totals; within-year slowdowns are not captured.
- Must not be used to screen or rank people for hiring.
