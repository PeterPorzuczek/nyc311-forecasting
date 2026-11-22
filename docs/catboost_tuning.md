# CatBoost tuning without holdout tuning — November 22, 2026

## Decision

Production retains `weekday_mean4`. The best CatBoost has **higher validation MAE**
(38.8909 vs 38.7169) and **slightly lower holdout MAE** (41.3780 vs 41.7004).
This is not a baseline victory on holdout MAE. CatBoost failed the requirement to
improve validation MAE by at least 2%, established before opening the holdout.
Its 0.77% holdout advantage does not retroactively change that rule.
Holdout RMSE also favors the baseline: 99.1931 vs 101.5571.

`config/production.json` preserves the best frozen parameters of the CatBoost
**candidate**. Scheduled comparisons therefore include the improved candidate,
the four-week mean and seasonal naive. Configuring CatBoost parameters does not force
its selection. Current data selects the four-week mean; future refits can switch
models only under the same validation rule.

## Why the original CatBoost lost

- Reproduced original MAE: **44.6726**, versus **38.7169** for the four-week mean.
  Training error was much lower (about 20.36 on average), indicating weak generalization.
  Six months of data limit the reliability of annual features.
- Removing `month`, `year_sin`, `year_cos` and `history_days` reduced MAE to **41.9034**.
  This is a controlled ablation of those features, not evidence that all time features are harmful.
- Adding weekly features without changing the model formulation produced **42.7903**:
  more features alone did not help.
- About **78% of the original CatBoost's excess absolute error** came from `OTHER`
  and `Illegal Parking`. Example: Brooklyn / Illegal Parking — 117.21 vs 70.83.
- Poisson does not directly optimize MAE. A controlled objective change to MAE with
  the old features improved the score to **41.1634**, but still did not beat the baseline.

## Changes

The v3 features represent area × category series identity, categorical weekday,
the median of four and the mean/variation of previous matching weekdays, weekly
trends, 7/28-day level ratios and deviations from a typical weekday.
All use only history available at prediction time. The offset variant learns a
correction to the four-week mean instead of reconstructing the entire level from zero.
Poisson offsets use logarithmic scale; MAE offsets use count scale. Tests check both
scales, data availability and restoration after serialization.

Best variant: **MAE, offset, seasonal/v3 features, depth=4, iterations=300,
learning_rate=0.05, l2_leaf_reg=100, seed=42, CPU threads=2**.
It reduced MAE relative to the old CatBoost by approximately **12.9%**.

## Protocol

Data: 184 days, May 21–November 20, 2026, 36 groups, 2,021,898 unique requests.
Validation: **September 12–October 23**, three 14-day blocks, 1,512 predictions.
Holdout: **October 24–November 20**, 1,008 predictions. Weekly refits, cutoff T−3
with a two-day maturity delay. Later evaluation dates can use earlier labels once
available, under the same rule for both methods.
Selection metric: MAE after rounding nonnegative forecasts to integers.
Each day × group has equal weight.

The 20-trial grid was recorded before tuning. The MongoDB training query restricted
rows to `date <= 2026-10-23` (5,616 rows), excluding holdout rows.
After all trials, `frozen_selection.json` was saved before final evaluation began.
The holdout was used only for the predefined deployment gate, never to tune features
or parameters. The historical baseline score for that period was already known from
an earlier run; it is not a newly collected independent period. No further tuning
trials were run after viewing holdout results.

| Variant | Validation MAE | Holdout MAE | Holdout RMSE |
|---|---:|---:|---:|
| Four-week mean | 38.7169 | 41.7004 | 99.1931 |
| Original CatBoost Poisson | 44.6726 | Not reevaluated | — |
| Frozen CatBoost MAE with offset | 38.8909 | 41.3780 | 101.5571 |

## Full grid — validation only

| Trial | MAE | RMSE | WAPE |
|---|---:|---:|---:|
| offset_m4_300 | 38.8909 | 91.6841 | 12.703% |
| offset_m4_100 | 38.9874 | 90.8039 | 12.735% |
| mae_small | 39.1733 | 88.1200 | 12.795% |
| offset_m4_600 | 39.1938 | 91.6203 | 12.802% |
| offset_m2_100 | 39.2216 | 90.1528 | 12.811% |
| offset_p2_100 | 39.3492 | 91.8047 | 12.853% |
| offset_m2_300 | 39.4107 | 91.7727 | 12.873% |
| mae_deep | 39.5397 | 88.6765 | 12.915% |
| offset_p3_100 | 39.6217 | 92.1440 | 12.942% |
| offset_p4_300 | 39.7778 | 91.9816 | 12.993% |
| offset_p3_300 | 40.0708 | 92.5839 | 13.089% |
| offset_p4_600 | 40.0714 | 91.7113 | 13.089% |
| offset_p2_300 | 40.1548 | 94.5952 | 13.116% |
| poisson_deep_regularized | 40.7672 | 89.8809 | 13.316% |
| legacy_mae_ablation | 41.1634 | 92.1197 | 13.445% |
| stationary_ablation | 41.9034 | 88.9504 | 13.687% |
| poisson_regularized | 42.0390 | 90.3839 | 13.731% |
| poisson_small | 42.3221 | 90.6795 | 13.824% |
| seasonal_ablation | 42.7903 | 95.4710 | 13.977% |
| legacy_reproduction | 44.6726 | 97.6373 | 14.592% |


## Audit and limitations

Full protocols, validation predictions, fold reports, feature importance, checksums
and the decision are stored locally in `artifacts/tuning_20261122` and persistently in
`%LOCALAPPDATA%/nyc311/runs/nyc311-tuning-20261122`. The decision is also recorded in
MongoDB's `tuning_runs` collection. The public comparison is available as
[JSON results](results/tuning_20261122.json).

Auxiliary CatBoost calculations were also limited to two threads during the experiment.
The earlier protocol/log remain in `runtime_v1`, and the change has a separate audit.
Reproducing the old model after that change gave identical MAE; no speedup was established.
After the experiment closed, atomic JSON writes gained retries for transient Windows
file locks. That later change did not alter model results.

Validation retrospectively reconstructs availability from one current snapshot and
does not recreate every historical source revision. The 184 days do not cover a full
year. Twenty trials carry a risk of fitting the validation period, and a small holdout
advantage is not evidence of a stable advantage. Subsequent independent forecasts
are evaluated after their data matures.

References: [CatBoost Pool baseline](https://catboost.ai/docs/en/concepts/python-reference_pool),
[Poisson and MAE](https://catboost.ai/docs/en/concepts/loss-functions-regression).
