<p align="center"><img src="plugins/github-profile-audit/.claude-plugin/icon.png" width="96"></p>

# GitHub Profile Audit

**Tells developers why their GitHub goes unnoticed, and exactly what to fix first.** A Claude plugin powered by machine-learning models trained on 20,934 real developers.

> **Built on:** [GitHub Developer Risk Prediction using Behavioral Analytics](https://github.com/tashok7003/GitHub-Developer-Productivity-Risk-Prediction-using-Behavioral-Analytics), the ML project where I collected the data and trained and evaluated the models. This repo is the product built on top of it.

```text
You:     Audit my GitHub, tashok7003
Claude:  Visibility risk: HIGH (77%) · actual: 3 followers, 4 stars
         Driving it: 0 of 14 repos licensed · 0 with topics · 0 gists
         Activity trend: ACTIVE (39% risk), only 12 active days last year
         Fix plan: 1. MIT license on all repos (15 min)  2. Topics on each repo (20 min)  3. Describe workradar-app, ...
```

---

## ⭐ Use it in Claude: no setup, no token, no install

Works in **Claude on the web, desktop and mobile** (Free plan included), and gives the **full audit with the activity trend**.

1. In Claude, open **Customize → Connectors**, then click **Add custom connector**.
2. Name it `GitHub Profile Audit` and paste this URL:
   ```
   https://github-profile-audit.onrender.com/mcp
   ```
3. Click **Add**, then just ask: **"Audit my GitHub profile: tashok7003"**

That's it. The connector holds its own read-only GitHub access, so you never need a token or to copy anything. *(The first request after a quiet period can take up to a minute while the free server wakes up.)*

---

## 1. The problem

GitHub is a hiring filter. Recruiters skim a profile for seconds, and early-career developers especially often have solid projects that nobody sees. The advice they find is generic ("be more active", "build projects"), so they can't tell:
- **What** is actually holding *their* profile back
- **Which** fix is worth their limited time
- **Whether** a change made any difference

**Opportunity:** turn 20,934 developers' worth of data into a personal, ranked, evidence-backed fix list, delivered inside the AI assistant people already use.

## 2. Who it's for

| User | Job to be done | What they get |
|---|---|---|
| **Job-seeking developers and freshers** (primary) | "Make my GitHub recruiter-ready before I apply." | Risk score, top weaknesses, a fix plan with time estimates, a rewritten bio and repo descriptions |
| **Career coaches and bootcamp mentors** | "Give each student specific, consistent feedback quickly." | The same audit for every student, so comparisons are like-for-like |
| **Open-source developers** | "Why doesn't my work get stars?" | Repo-hygiene gaps by name, plus discovery advice |

**Explicitly not for:** screening or ranking job candidates. The models measure *visibility signals*, not skill, and the product declines that use (see decision 6).

## 3. The product

One request → one report:
1. **Verdict:** visibility risk (High / Medium / Low) with probabilities, next to the person's *real* followers and stars.
2. **Why:** the signals pushing risk up and down, each with the person's own numbers.
3. **Activity trend:** whether their contribution pace is slipping (early warning).
4. **Repo health:** the exact repos missing a license, description, topics or demo link.
5. **Fix plan:** at most 7 actions, ranked by impact ÷ effort, each with evidence and a time estimate.
6. **Rewrites:** a new bio, and descriptions for repos that lack one.

## 4. Key product decisions

| # | Decision | Options considered | Chose | Why |
|---|---|---|---|---|
| 1 | **What "visibility" means** | Followers only · followers + stars | **Followers + stars** | Followers measure interest in the *person*, stars in their *work*. A fresher with an unknown name but a popular repo *is* visible. |
| 2 | **Accuracy vs trustworthy advice** | Plain XGBoost (69.6%) · monotonic XGBoost (68.8%) | **Monotonic**, −0.8 points | The more accurate model said "5 new repos *raises* your risk" while advising "publish more". Contradictory advice destroys trust faster than 0.8 points of accuracy. |
| 3 | **Redefine a failing feature** | Keep the 3-class decline model (82% "accuracy") · redesign | **Redesigned as binary, optimised for recall** | The 82% came from predicting "Active" for everyone; it caught 1–2% of real slowdowns. The redesign catches 63%. The metric now matches the user's need. |
| 4 | **Zero-install** | Ship the XGBoost model files · export to plain Python | **Plain Python** | In testing, model files broke across XGBoost versions ("input stream corrupted"). Any install step loses users; the export gives identical predictions with no dependencies. |
| 5 | **Token friction** | Require a GitHub token · profile-only fallback · profile + repository fallback | **No-token mode using profile + repository signals** | The first audit should work with zero setup. The first fallback used profile signals only (62.7%), but the repo data was already being downloaded, and adding it reaches **66.4%**, only 2.4 points below the full audit. The token then adds the activity trend (progressive onboarding). |
| 6 | **Guardrails** | Allow any use · restrict | **Decline candidate screening; no growth hacks** | Protects users from misuse (biased hiring filters) and protects the product's credibility (no follow-for-follow or star-buying advice). |
| 7 | **Distribution** | Web app · CLI · Claude plugin · Claude connector | **Claude connector first; plugin and skill for power users** | Meet users where they already ask for career help. The first versions needed a token, an install or copy-paste, and cloud sandboxes blocked GitHub entirely. A hosted connector removes every step for non-technical users. |

## 5. Success metrics

| Type | Metric | Current | Target |
|---|---|---|---|
| **Quality** (model) | Visibility accuracy, 3 classes | **68.8%** (baseline 41.0%) | ≥ 70% next model version |
| | Slowdowns caught (activity trend) | **63%** at 27% precision (18% base rate) | ≥ 35% precision at the same recall |
| **Reliability** | Plugin vs original models | **100%** identical (1,500 rows) | stays 100% (offline tests) |
| | Test suite (plugin + connector) | **66 / 66** passing | 100% on every release |
| **Report quality** | [Report rubric](evals/report_rubric.md) score | **11.25 / 12** average, latest single audit **12/12**, must-pass scenarios **3/3** ([details](evals/results/rubric_2026-12-01.md)) ✅ | ≥ 11 / 12, 0 invented numbers |
| **Live accuracy** | [Live benchmark](evals/live_benchmark.py) on 150 fresh developers | **59.3%** (baseline 49.3%) ❌ 9.5 points below test | within 5 points of test accuracy (v4) |
| | Severe errors (High ↔ Low) on fresh developers | **6.7%** ✅ | ≤ 10% |
| **Outcome** (north star) | Users whose risk level improves on a re-audit after fixes | not measured yet | ≥ 50% of returning users |
| **Adoption** | Installs · re-audits per user | launch pending | first 100 installs |

## 6. Roadmap

| Now | Next | Later |
|---|---|---|
| ✅ Report-quality rubric (11.25 / 12, scenarios 3 / 3) | **v4: retrain with random GitHub users** to close the 9.5-point live gap | Monthly activity signals to catch slowdowns earlier |
| ✅ Flag "legacy visibility" (popular but dormant) in reports | Re-audit comparison ("you moved from High 77% → Medium 52%") | Role-specific profiles (data analyst vs backend vs ML) |
| Publish on Claude Code marketplaces and Agensi | One-click fixes (licenses, topics, descriptions) through the GitHub API, with user approval | Benchmarks by country and experience level |
| Collect first user feedback | Batch mode for coaches (a class of students) | |

## 7. What the live test taught us

Testing on **150 developers the model had never seen** gave **59.3%** accuracy, compared with 68.8% on the test set. Two lessons:
1. **The sample matters.** Training data came from contributors to big open-source projects, who are more active than typical GitHub users. The model is most reliable for the people it learned from. *Action:* v4 adds random users to training.
2. **"Legacy visibility" is a blind spot.** 4 of the 10 biggest misses had **zero contributions last year** but popular older work. The model reads *current* behaviour, so it rates them as at risk. *Action:* the audit now flags this case (`legacy_visibility`), so the report explains it instead of contradicting the user's reality.

Big mistakes are still rare: only **6.7%** of profiles were rated at the opposite extreme.

---|---|---|
| ✅ Report-quality rubric (11.25 / 12, scenarios 3 / 3) | **v4: retrain with random GitHub users** to close the 9.5-point live gap | |
| ✅ Flag "legacy visibility" (popular but dormant) in reports | Re-audit comparison ("you moved from High 77% → Medium 52%") | Monthly activity signals to catch slowdowns earlier |
| Publish on Claude Code marketplaces and Agensi | One-click fixes (licenses, topics, descriptions) through the GitHub API, with user approval | Role-specific profiles (data analyst vs backend vs ML) |
| Collect first user feedback | Batch mode for coaches (a class of students) | Benchmarks by country and experience level |

---

## Install

**Easiest:** the Claude connector above (Claude web, desktop, mobile; no setup). The plugin and skill below are for Claude Code users and offline use.

### Claude Code
```bash
/plugin install github-profile-audit --marketplace tashok7003/github-profile-audit
```
On older Claude Code versions, use two steps:
```bash
/plugin marketplace add tashok7003/github-profile-audit
/plugin install github-profile-audit@github-profile-audit
```
Then ask *"Audit the GitHub profile torvalds"*, or run `/github-profile-audit:github-profile-audit <username>`. For several profiles, the bundled **`github-profile-auditor`** subagent runs each audit in its own context.

For the full audit, set a GitHub token (classic, **no scopes**, [create one](https://github.com/settings/tokens)): `export GITHUB_TOKEN=ghp_xxx`, or sign in with `gh auth login`. Without a token it runs in **no-token mode** (profile + repositories, 66.4% test accuracy; no activity trend).

### Claude app (claude.ai / desktop)
1. Download [`dist/github-profile-audit.zip`](dist/github-profile-audit.zip).
2. In Claude: **Customize → Skills → + → Upload a skill**.
3. Turn on code execution, and allow `api.github.com` in the code-execution network settings.

The Claude app usually has no GitHub token, so it runs **no-token mode**. Use Claude Code with a token for the activity trend.

**Requirements:** Python 3.8+, nothing to install.

### Where it works
| Environment | Works? |
|---|---|
| Claude Code on your computer (terminal, VS Code, desktop app) | ✅ full mode with a token, no-token mode without |
| Claude app (claude.ai, desktop, mobile) with the skill uploaded | ✅ no-token mode, once `api.github.com` is allowed in the code-execution network settings |
| **Claude web, desktop, mobile with the connector** | ✅ **full audit with activity trend**, no token or setup for users |
| Claude Code **on the web** (cloud sessions) | ✅ via **paste mode**: the sandbox blocks GitHub user data, so Claude gives you two public links, you open them in your browser and paste the text, and it audits that exact data. It never estimates results from other sources |
| Anywhere GitHub is blocked or rate-limited | ✅ paste mode, as above |

---

## Under the hood

| Model | Question | Held-out test result |
|---|---|---|
| Visibility risk | Will the developer *and their work* go unnoticed? | **68.8%** accuracy (baseline 41.0%), ROC-AUC 0.853 · **live: 59.3%** on fresh developers (baseline 49.3%) |
| Activity trend | Is this year's pace below half of last year's? | catches **63%** of slowdowns, 27% precision (base rate 18%) |
| No-token mode | Same as visibility, from profile + repository signals only | **66.4%** accuracy (baseline 41.0%), ROC-AUC 0.840 |

- **Leak-free:** followers and stars are never inputs; predictions come from 54 activity and profile signals the developer controls.
- **Monotonic:** more original work can never raise the predicted risk.
- **Explainable:** per-feature contributions add up exactly to each prediction.

```text
username ─► GitHub GraphQL (one read-only call) ─► 54 features (same code as training)
        ─► visibility model + activity-trend model (pure-Python scorer) ─► JSON ─► Claude writes the report
```

Full methodology: [`methodology.md`](plugins/github-profile-audit/skills/github-profile-audit/reference/methodology.md) · data, training and reports: [ML project](https://github.com/tashok7003/GitHub-Developer-Productivity-Risk-Prediction-using-Behavioral-Analytics).

## Evaluation

| Layer | Test | Status |
|---|---|---|
| Model quality | Held-out test sets in the ML project | ✅ see table above |
| Model parity | Plugin scorer vs original XGBoost, 1,500 real rows | ✅ identical |
| No-token parity | Token-free REST data → same features as GraphQL training data, 50 test profiles | ✅ identical |
| Feature parity | GitHub data → features vs training code, 50 test profiles | ✅ identical |
| Behaviour and edge cases | Monotonicity, thresholds, empty accounts, organizations, URLs, no-token mode | ✅ |
| Environments and pastes | Blocked sandboxes, proxies, rate limits, bad tokens, network down; pasted data with code fences, prose, wrong order, cut-off JSON, HTML pages, Firefox/Chrome viewers, other users' repos, 300+ repos | ✅ [`test_edge_cases.py`](evals/test_edge_cases.py) |
| Live accuracy | [`evals/live_benchmark.py`](evals/live_benchmark.py) on 150 fresh random developers | ✅ measured: **59.3%** accuracy, 58.3% balanced (chance 33%), 6.7% severe errors ([results](evals/results/live_benchmark_2026-11-30.md)) |
| Report quality | [`evals/report_rubric.md`](evals/report_rubric.md): 12 checks + 3 must-pass scenarios | ✅ average **11.25 / 12**, scenarios **3 / 3**, 0 invented numbers since v1.4.1 ([results](evals/results/rubric_2026-12-01.md)) |

```bash
python -m unittest discover -s evals -v                 # offline, no installs
python evals/live_benchmark.py --per-stratum 50          # live, needs GITHUB_TOKEN
```

<details>
<summary><b>Repository layout and maintenance</b></summary>

```text
.claude-plugin/marketplace.json          # Claude Code marketplace
plugins/github-profile-audit/
  .claude-plugin/plugin.json
  skills/github-profile-audit/           # SKILL.md, scripts (audit, scorer, GraphQL), models, reference docs
  agents/github-profile-auditor.md       # subagent for multi-profile audits
evals/                                   # offline tests, live benchmark, report rubric
tools/                                   # export models, build fixtures, package the ZIP
dist/github-profile-audit.zip            # Claude app upload
```

After retraining the ML project:
```bash
python tools/export_models.py --ml-repo ../GitHub-Developer-Productivity-Risk-Prediction-using-Behavioral-Analytics
python tools/build_fixtures.py --ml-repo ../GitHub-Developer-Productivity-Risk-Prediction-using-Behavioral-Analytics
python -m unittest discover -s evals && python tools/package_skill.py
```
Each exported model records the ML-project commit it came from.
</details>

## Hosting the connector (owner)

The connector is a small remote MCP server ([`server/app.py`](server/app.py)). It runs the **same audit code** as the plugin, so its results are identical.

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/tashok7003/github-profile-audit)

1. Click the button, sign in to Render with GitHub, and keep the **Free** plan.
2. When asked for `GITHUB_TOKEN`, paste a classic token with **no scopes** ([create one](https://github.com/settings/tokens)). It only reads public data.
3. After the deploy, open `https://<service>.onrender.com/health`; it should say `"status": "ok"`. The connector URL is `https://<service>.onrender.com/mcp`.
4. **Keep it awake:** in this repo go to **Settings → Secrets and variables → Actions → Variables** and add `CONNECTOR_URL` = `https://<service>.onrender.com`. The [keep-warm workflow](.github/workflows/keep-warm.yml) then pings it every 10 minutes, so users don't hit a cold start.

**Built-in protection:**
- tools are read-only;
- results are cached for 30 minutes per user;
- there's an hourly audit limit (600 by default), to protect the token's GitHub quota;
- internal errors are never shown to users;
- usernames aren't logged.

Run it locally with `pip install -r server/requirements.txt`, then `GITHUB_TOKEN=ghp_xxx uvicorn server.app:app --port 8000`. Tests: `python -m unittest discover -s evals` (10 connector tests, which run when the server dependencies are installed).

## Privacy and limits
- **Read-only:** calls go only to `api.github.com`. Nothing is stored or sent elsewhere, and tokens are never printed.
- **Associations, not guarantees:** trained on developers from large open-source projects, who are more active than average. Private work is invisible except as a count.

## License
MIT © Ashok T · [GitHub](https://github.com/tashok7003) · [LinkedIn](https://linkedin.com/in/ashok--profile)
