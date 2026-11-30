# GitHub Profile Audit

Audits any GitHub profile with machine-learning models trained on 20,934 real developers. Claude scores visibility risk (will the developer and their work go unnoticed?), checks whether their contribution activity is slowing down, names the repositories that need a license, description, topics or demo link, and returns a ranked, evidence-based fix plan.

**Install (Claude Code):**
```
/plugin install github-profile-audit --marketplace tashok7003/github-profile-audit
```

**Use:** ask Claude to "audit the GitHub profile <username>", or run `/github-profile-audit:github-profile-audit <username>`. For several profiles, the `github-profile-auditor` subagent runs each audit in its own context.

**Setup:** Python 3.8+, nothing to install. For the full audit set `GITHUB_TOKEN` (a classic token with no scopes) or sign in with the GitHub CLI (`gh auth login`). Without a token it runs a no-token audit (profile + repositories, no activity trend).

**Models, data and evaluation:** https://github.com/tashok7003/github-profile-audit and the ML project https://github.com/tashok7003/GitHub-Developer-Productivity-Risk-Prediction-using-Behavioral-Analytics
