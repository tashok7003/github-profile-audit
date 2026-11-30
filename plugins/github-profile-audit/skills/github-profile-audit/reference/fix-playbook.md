# Fix Playbook

Map each signal from `audit.py` to concrete actions. Use only what the evidence supports, and cite the numbers and repo names.

## Visibility drivers (controllable)

| Signal | Typical evidence | Action | Effort |
|---|---|---|---|
| `total_projects`, `original_repos`, `public_repos` low | under ~10 original repos | Publish finished coursework and side projects sitting locally: clean them, add a README, push. Finished beats ambitious. | Medium |
| `repos_created_1y` low | 0–1 this year | Ship one small, complete project a month. | Medium |
| `public_gists` = 0 | 0 gists | Turn 3–5 reusable snippets (SQL queries, pandas helpers, configs) into gists with clear titles. | Low |
| `pct_with_license` low | most repos unlicensed | Add an MIT license (GitHub → Add file → Create new file → `LICENSE` → choose template). | Low |
| `pct_with_topics` low | repos without topics | Add 3–5 topics per repo (`python`, `sql`, `data-analysis` …) so they show up in GitHub search. | Low |
| `pct_with_description` low | repos without a description | Write one line per repo: *what it does + stack + result*. | Low |
| `pct_with_homepage` low | no demo links | Deploy the best project (Streamlit Cloud, GitHub Pages, Vercel) and add the link. | Medium |
| `pinned_repos` < 4 | | Pin the 4–6 best original repos. | Low |
| `has_profile_readme` = 0 | | Create a `<username>/<username>` repo with a profile README (template below). | Low |
| `has_blog` = 0 | | Add a portfolio, LinkedIn or blog link to the profile. | Low |
| `has_bio` = 0 / short bio | | Bio formula: `<Role> · <2-3 core tools> · <what you're building/seeking>` (≤160 chars). | Low |
| `following` low | under 10 | Follow maintainers of tools you use and people in your field; engage through issues and discussions. | Low |
| `prs_1y` / `prs_90d` low | 0–2 PRs | Fix docs, typos or small bugs in libraries you use. PRs to popular repos are the fastest route to visibility. | Medium |
| `reviews_1y` low | 0 reviews | Review pull requests in projects you follow; maintainers notice reviewers. | Medium |
| `active_days_1y` low | under 50 days | Small, regular sessions (2–3 per week) beat rare bursts. | Medium |
| `days_since_last_push` high | 90+ days | Push a meaningful update to the best project (README, tests, a feature), not an empty commit. | Low |
| `fork_pct` high | over 40% | Archive or delete untouched forks so original work stands out. | Low |
| `private_contribs_*` high | | Their real activity is hidden. Suggest *Settings → Public profile → Show private contributions* and open-sourcing one suitable project. | Low |

## Activity trend (at risk)
Use gently, and only for the user's own profile:
- Low `active_days_prev_1y` with a long `longest_streak_prev_1y` = burst-style activity, the pattern most likely to fade. Suggest a light weekly rhythm.
- Few `repos_contributed_prev_1y` = activity tied to one project. Suggest contributing to a second repo.

## Goal-specific priorities
- **Job hunting:** pinned repos → READMEs with problem, approach and results → bio with role keywords → profile README → licenses and topics → a regular commit rhythm.
- **Freelancing:** website link, contact in the profile README, case-study READMEs with screenshots or demos.
- **Open source:** PRs and reviews on popular projects; issues with reproductions.

## Never recommend
Buying stars or followers, follow-for-follow schemes, auto-commit bots, empty commits, mass-forking, or misrepresenting experience.

## Profile README template
```markdown
# Hi, I'm <Name> 👋
<Role> focused on <domain>. Currently <building / learning / open to ...>.

**Tech:** <tool> · <tool> · <tool> · <tool>

### Featured projects
- **[<Project>](link)**: <one-line outcome with a number>
- **[<Project>](link)**: <one-line outcome with a number>

📫 <email> · [LinkedIn](link)
```
