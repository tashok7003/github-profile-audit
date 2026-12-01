---
name: github-profile-audit
description: "Audit a GitHub profile with ML models trained on 20,934 developers: visibility risk, activity trend, and a ranked fix plan. Use to review or improve a GitHub profile."
license: MIT
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/audit.py *), Bash(python ${CLAUDE_SKILL_DIR}/scripts/audit.py *)
---

# GitHub Profile Visibility Audit

Two trained models, running locally with **plain Python, no installs**:

| Model | Question | Quality (held-out test set) |
|---|---|---|
| **Visibility risk** (High / Medium / Low) | Will this developer *and their work* go unnoticed? | 68.8% on its test set (41% baseline); **59.3% on 150 fresh random developers** (49% baseline), with only 6.7% severe High↔Low errors |
| **Activity trend** (At risk / Active) | Is this year's contribution pace falling below half of last year's? | Catches 63% of slowdowns; 27% of its flags are correct (18% base rate) |

Visibility = followers (interest in the person) + stars (interest in their work). Neither is a model input: predictions come only from activity and profile signals, so the drivers point to things the developer can change.

## When to use
- "Review / audit / roast my GitHub profile", "is my GitHub good enough for job applications?"
- "Why does nobody follow or star my work?", "make my GitHub recruiter-ready"
- Checking a profile before an interview, or tracking improvement after changes

**Do not** use this to screen, rank or reject *other people* for hiring. The models measure visibility signals, not skill or productivity. If asked to, explain this and decline that use.

## Inputs
- A GitHub **username** (a profile URL or `@name` also works).
- Optional: the user's goal (job hunting, freelancing, open-source reputation) and target role. Ask once if it isn't clear, because it changes the priorities.

## Steps

1. **Run the audit** (Python 3.8+, no installs):
   ```bash
   python3 ${CLAUDE_SKILL_DIR}/scripts/audit.py <username>
   ```
   - If `${CLAUDE_SKILL_DIR}` is not substituted in your environment (e.g. the Claude app), run `python3 scripts/audit.py <username>` from this skill's folder. On Windows use `python` if `python3` is not found.
   - In Claude Code the username may arrive as the command argument: $ARGUMENTS
   - **Full mode** (both models, activity data) needs a GitHub token. The script finds one in `GITHUB_TOKEN`, `GH_TOKEN` or the GitHub CLI (`gh auth token`). A classic token with **no scopes** is enough: github.com/settings/tokens.
   - **Token blocked or invalid?** The script falls back to no-token mode by itself and adds a warning.
   - **No token?** The script falls back automatically to **no-token mode**: a visibility model on 26 profile and repository signals (66.4% test accuracy, vs 68.8% with a token), full repo checks, and no activity trend. Tell the user that a token adds the activity trend and activity-based drivers.
   - Network: read-only calls to `api.github.com` only. In the Claude app, `api.github.com` must be allowed in the code-execution network settings; there is usually no token there, so no-token mode is expected.
   - On `{"error": ...}`, act on `error_type`:
     - `rate_limit`: suggest a token, or retrying after the limit resets.
     - `not_found`: confirm the spelling.
     - `bad_token`: ask the user to create a new token.
     - `blocked`: this environment (e.g. Claude Code on the web, a locked-down sandbox) doesn't allow GitHub user data. Say so in one sentence, then offer two options, in this order: (1) the **connector** in a normal Claude chat, the easiest route, giving the full audit with the activity trend (the first `works_in` entry has the URL and steps); (2) **paste mode** right here (step 1b). **Never** produce an audit from web summaries, memory or guesses: the models need exact inputs.
     - `bad_input`: the username isn't valid; ask for the correct one.
   - If the output has `warnings`, mention them briefly in the report (e.g. full mode fell back to no-token mode, or the repository list was incomplete).

1b. **Paste mode** (when GitHub is blocked, or the user prefers it):
   1. Give the user the two links from the error's `paste_mode.urls` and ask them to open each one in their own browser (public, no login needed), select all, copy, and paste the text back here.
      - Firefox: click **Raw Data** first. Chrome: untick **Pretty-print** if it's shown.
      - If they have more than 100 repositories, also ask for `...&page=2` (and `page=3`).
   2. Save everything they pasted, exactly as given, to a file, and run:
      ```bash
      python3 ${CLAUDE_SKILL_DIR}/scripts/audit.py <username> --paste <file>
      ```
   3. If the result is a `bad_paste` error, relay its message (it says exactly what to re-copy). Never fix or fill in the pasted data yourself.
   - Paste mode gives the no-token audit (no activity trend).
     - An organization or bot account: the audit doesn't apply.

2. **Read the JSON:**
   - `visibility.level` and `probabilities`: the verdict.
   - `visibility.raising_risk` / `lowering_risk`: the model's drivers, with values. `controllable: false` means context only (e.g. account age); never give advice on those.
   - `actual.band`: where the person really is today (from real followers and stars).
   - `activity_trend` (full mode): slowdown risk with its own drivers. The trend model sees **only the previous year's activity**, so explain it with those drivers, never with this year's numbers or the change between years.
   - `activity`: commits, PRs, reviews, active days for the last year.
   - `repo_checks`: forks %, stars, pinned repos, profile README, and **named repos** missing descriptions, licenses, topics or demo links. **Use `missing_counts` for totals**; the name lists are capped at 25.
   - `how_to_read`: a driver "raises risk" when its value is worse than typical for visible developers (e.g. *too few* repos or active days). For counts, activity and repo hygiene, more never raises risk. **Never invent other explanations.**
   - `legacy_visibility` (full mode): `true` when the person is more visible than predicted but made fewer than 10 contributions in the last year. Explain it as visibility earned by past work that is at risk while the account is dormant.
   - `profile_fields`: bio, company, location, website, X/Twitter.

3. **Interpret predicted vs actual band:**
   - Same band: the signals explain their reach. Fix the signals.
   - Predicted *better* than actual (e.g. predicted Medium, actual High): strong profile, weak discovery. Prioritise distribution: share projects, contribute PRs to popular repos, link GitHub from LinkedIn and the resume.
   - Predicted *worse* than actual: the reach comes from outside GitHub (employer, content, talks), or from **past work**. If `activity.contributions_1y` is near 0, call it *legacy visibility*: earned by older projects, at risk while the account is dormant. Prioritise presentation and a fresh, visible contribution. (In the live benchmark, 4 of the 10 biggest misses were exactly this case.)

4. **Build the fix plan** using `reference/fix-playbook.md`:
   - Start from **controllable** `raising_risk` drivers, then `repo_checks` gaps, then empty `profile_fields`.
   - **Max 7 actions**, ranked by impact ÷ effort. Each action must cite concrete evidence, naming repos where possible ("`sales-dashboard` and `sql-practice` have no license").
   - Never suggest fake activity, follow-for-follow, buying stars, commit bots, or padding with forks.
   - Don't suggest changing context-only signals (`controllable: false`: account age, the hireable flag, the repos-to-gists mix) as ways to raise visibility.

5. **Respond in this format:**
   ```
   ## GitHub Visibility Audit: @username
   **Visibility risk: HIGH** (High 80% · Medium 16% · Low 4%)
   Actual today: 3 followers · 4 stars (High band)

   ### What's driving it
   - ⬆️ Raising risk: <label>: <value> ... (controllable ones first)
   - ⬇️ Working for you: <label>: <value> ...

   ### Activity trend: ACTIVE / AT RISK (<p>% chance of slowing down)
   <1-2 lines: last year's active days, PRs, reviews, and what the trend drivers say>

   ### Repo health
   <3-5 bullets with numbers and repo names>

   ### Fix plan (ranked)
   | # | Action | Evidence | Effort |
   |---|--------|----------|--------|

   ### Rewrites
   <new bio (≤160 chars); descriptions for up to 3 named repos missing one>

   _Models trained on 20,934 GitHub developers. Visibility: 69% on its test set, 59% on fresh random
   developers (3 classes). Activity trend: catches 63% of slowdowns. Associations, not guarantees._
   ```
   In no-token mode, drop the Activity trend section and add one line saying a token unlocks it.

6. **Offer one follow-up:** write a profile README (template in the playbook), or re-run the audit after the changes to show the new score.

## Honesty rules
- Always show the model-quality line, including the **live** accuracy (59%): that's what a new user should expect. Never present a score as certain.
- Say plainly that followers and stars are not inputs, and that the models read public signals, not skill.
- Present the activity trend as an early-warning signal of moderate strength, never as a verdict about someone's work ethic.
- Private work is invisible to the models. If `private_contribs` are high, say that their real activity is likely higher than it looks.

## Files
- `scripts/audit.py`: fetches the data, builds features, scores, runs repo checks (stdlib only)
- `scripts/scorer.py`: dependency-free evaluator for the exported models (matches XGBoost exactly)
- `scripts/gh_data.py`: GraphQL query and parser, identical to the training data pipeline
- `scripts/*.json`: model files (visibility, activity trend, no-token visibility)
- `reference/fix-playbook.md`: action library mapped to each signal
- `reference/methodology.md`: data, targets, features, evaluation, limitations
