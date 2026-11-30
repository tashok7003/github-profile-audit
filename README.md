<p align="center"><img src="plugins/github-profile-audit/.claude-plugin/icon.png" width="96"></p>

# GitHub Profile Audit: a Claude plugin

**Audit any GitHub profile with machine-learning models trained on 20,934 real developers.** Claude scores how likely the developer *and their work* are to go unnoticed, checks whether their activity is slowing down, names the repos that need fixing, and returns a ranked, evidence-based fix plan.

> **Built on:** [GitHub Developer Risk Prediction using Behavioral Analytics](https://github.com/tashok7003/GitHub-Developer-Productivity-Risk-Prediction-using-Behavioral-Analytics), the ML project where the data was collected and the models were trained and evaluated.

```text
You:     Audit my GitHub, tashok7003
Claude:  GitHub Visibility Audit: @tashok7003
         Visibility risk: HIGH (High 77% · Medium 20% · Low 3%) · actual: 3 followers, 4 stars
         Driving it: 0 of 14 repos licensed · 0 with topics · 0 gists
         Activity trend: ACTIVE (39% risk), only 12 active days last year
         Fix plan: 1. MIT license on all repos  2. Topics on each repo  3. Describe workradar-app, ...
```

---

## Install

### Claude Code
```bash
/plugin install github-profile-audit --marketplace tashok7003/github-profile-audit
```
On older Claude Code versions, use two steps:
```bash
/plugin marketplace add tashok7003/github-profile-audit
/plugin install github-profile-audit@github-profile-audit
```
Then just ask: *"Audit the GitHub profile torvalds"*, or run `/github-profile-audit:github-profile-audit <username>`.
For several profiles, the bundled **`github-profile-auditor`** subagent runs the audits in its own context.

For the full audit (activity data + activity-trend model), give it a GitHub token. A classic token with **no scopes** is enough ([create one](https://github.com/settings/tokens)):
```bash
export GITHUB_TOKEN=ghp_xxx           # or: gh auth login   (the GitHub CLI token is picked up automatically)
```
Without a token it still works in **profile-only mode**.

### Claude app (claude.ai / desktop)
1. Download [`dist/github-profile-audit.zip`](dist/github-profile-audit.zip).
2. In Claude: **Customize → Skills → + → Upload a skill**, and choose the ZIP.
3. Make sure **code execution** is on, and that `api.github.com` is allowed in your code-execution network settings.

The Claude app usually runs without a GitHub token, so it uses **profile-only mode**. Use Claude Code for the full audit.

**Requirements:** Python 3.8+. **Nothing to install**: the models run in plain Python.

---

## What it measures

| Model | Question | Held-out test result | Baseline |
|---|---|---|---|
| **Visibility risk** (High / Medium / Low) | Will the developer *and their work* go unnoticed? | **68.8%** accuracy, ROC-AUC **0.853** | 41.0% |
| **Activity trend** (At risk / Active) | Is this year's contribution pace below half of last year's? | catches **63%** of slowdowns, **27%** precision | 18% base rate |
| Profile-only visibility (no token) | Same question, profile signals only | **63.9%** accuracy | 34.5% |

- **Visibility:** High = under 20 followers **and** under 10 stars; Low = 100+ followers **or** 100+ stars.
- **No outcome leakage:** followers and stars are **never model inputs**. Predictions come from 54 activity and profile signals the developer controls.
- **Monotonic model:** more original work can never raise the predicted risk, so the advice is always consistent.

Full methodology: [`methodology.md`](plugins/github-profile-audit/skills/github-profile-audit/reference/methodology.md) · training code, data and reports: [ML project](https://github.com/tashok7003/GitHub-Developer-Productivity-Risk-Prediction-using-Behavioral-Analytics).

---

## Evaluation

| Layer | How it's tested | Result |
|---|---|---|
| Model quality | Held-out test sets in the [ML project](https://github.com/tashok7003/GitHub-Developer-Productivity-Risk-Prediction-using-Behavioral-Analytics#-results) | see table above |
| Model parity | Bundled pure-Python scorer vs the original XGBoost models on 1,500 real rows | ✅ identical (max difference < 1e-6, 100% same labels) |
| Feature parity | GitHub data → features vs the ML project's training code, 50 test profiles | ✅ identical |
| Behaviour | Monotonicity, valid probabilities, decision threshold, explanations add up exactly | ✅ pass |
| Edge cases | Empty/new accounts, organizations, URLs and `@names`, no-token mode, output schema | ✅ pass |
| Live accuracy | [`live_benchmark.py`](evals/live_benchmark.py): fresh developers balanced across follower ranges | run it yourself; results go to `evals/results/` |
| Report quality | [`report_rubric.md`](evals/report_rubric.md): 12-point checklist + 3 must-pass scenarios | manual |

Run the offline suite (no network, no installs):
```bash
python -m unittest discover -s evals -v
```
Run the live benchmark (needs `GITHUB_TOKEN`, about 10 minutes):
```bash
python evals/live_benchmark.py --per-stratum 50
```

---

## How it works

```text
username ──► GitHub GraphQL API (one read-only call)
               │  profile · up to 100 repos · commits/PRs/issues/reviews for 3 time windows
               ▼
         54 features  (same code as the training pipeline)
               ▼
   ┌───────────────────────────────┬───────────────────────────────┐
   │ Visibility risk               │ Activity trend                │
   │ monotonic ordinal XGBoost     │ class-weighted XGBoost        │
   └───────────────────────────────┴───────────────────────────────┘
               ▼   exported to JSON, scored in pure Python with per-feature contributions
         JSON ──► Claude writes the report + ranked fix plan (SKILL.md)
```

```text
.claude-plugin/marketplace.json          # Claude Code marketplace
plugins/github-profile-audit/
  .claude-plugin/plugin.json
  skills/github-profile-audit/
    SKILL.md                             # instructions Claude follows
    scripts/audit.py                     # fetch → features → score → repo checks
    scripts/scorer.py                    # dependency-free XGBoost scorer
    scripts/gh_data.py                   # GraphQL query + parser (same as training)
    scripts/*.json                       # exported models
    reference/                           # fix playbook, methodology
  agents/github-profile-auditor.md       # subagent for multi-profile audits
evals/                                   # offline tests, live benchmark, report rubric
tools/                                   # export models, build fixtures, package the ZIP (developer only)
dist/github-profile-audit.zip            # Claude app upload
```

**Updating the models** after retraining the ML project:
```bash
python tools/export_models.py --ml-repo ../GitHub-Developer-Productivity-Risk-Prediction-using-Behavioral-Analytics
python tools/build_fixtures.py --ml-repo ../GitHub-Developer-Productivity-Risk-Prediction-using-Behavioral-Analytics
python -m unittest discover -s evals
python tools/package_skill.py
```
Each exported model records the ML-project commit it came from.

---

## Privacy, safety and limits
- **Read-only:** calls go only to `api.github.com`. Nothing is stored or sent anywhere else. Tokens are read from the environment and never printed.
- **Not for hiring decisions:** the models measure *visibility signals*, not skill or productivity. The skill declines to screen or rank candidates.
- **Associations, not guarantees:** trained on a snapshot of developers from large open-source projects (more active than average). Private work is invisible except as a count. The activity trend is a moderate early-warning signal (ROC-AUC 0.68).

## License
MIT © Ashok T · [GitHub](https://github.com/tashok7003) · [LinkedIn](https://linkedin.com/in/ashok--profile)
