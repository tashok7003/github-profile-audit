# Live benchmark: 2026-11-30

- Developers scored: **150** (skipped 0: deleted, renamed or organization accounts)
- Sampling: random GitHub users, 50 per follower range, random creation dates 2010-2025
- Model: XGBoost (monotonic, ordinal) (test accuracy on its own test set: 68.8%)

| Metric | Live result |
|---|---|
| Accuracy (3 classes) | **59.3%** |
| Balanced accuracy (mean per-class recall) | **58.3%** |
| Majority-class baseline on this sample | 49.3% |
| Severe errors (High predicted Low, or Low predicted High) | 6.7% |

**Confusion matrix** (rows = actual band, columns = predicted)

| actual \ predicted | High | Medium | Low | recall |
|---|---|---|---|---|
| **High** | 17 | 14 | 0 | 55% |
| **Medium** | 5 | 26 | 14 | 58% |
| **Low** | 10 | 18 | 46 | 62% |

Runtime: 6.1 min. Raw results: `live_benchmark_2026-11-30.json`.
