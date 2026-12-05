# Relative-residual CatBoost candidate, December 5, 2026

NYC production enables `catboost_relative_residual: true` for its CatBoost MAE
candidate. This changes the candidate, not the selection rule: CatBoost still
needs at least 2% lower selection MAE than the best valid baseline. The saved
candidate identity remains `catboost_mae`; `target_transform` records
`weekday_relative_residual` in model and candidate diagnostics.

## Method

For each historical or forecast row, use the four-week matching-weekday mean
available at that row's cutoff, `b`, and `s = max(b, 20)`.

- Train on residual target `(count - b) / s`, with weights `s / mean(s)`.
- Divide count-valued lag, rolling-level, variability and weekday features by
  `s`, and include `log1p(s)`. Calendar and existing ratio features are unchanged.
- Fit MAE with no Pool baseline and `boost_from_average=False`.
- Restore counts as `max(0, b + s * predicted_residual)` before the existing
  nonnegative half-up integer rounding.

The weighted residual absolute-error objective is proportional to the original
count absolute-error objective; it is not percentage-error optimization.
The existing 300 iterations, depth 4, learning rate 0.05, L2 100, seed 42 and
two CPU threads are unchanged.

The option requires MAE, weekday offset and seasonal v3 features. Disabled
configuration hashes and legacy pickle predictions are preserved. The new
configuration hash distinguishes transformed artifacts even though the
underlying causal feature schema remains v3. Public model details describe
only transformations actually recorded for each publication or candidate.

## Retrospective evidence

The fixed experiment compared the existing CatBoost and nine modifications
with `weekday_mean4`. It used 184 mature days (June 2 to December 2), 42 series,
weekly refits and a three-day availability lag. Selection covered September 24
to November 4; the best variant was frozen before its November 5 to December 2
audit. These dates had already been inspected in earlier work: this is not a
fresh independent holdout. Current source revisions were used, not historical
as-known data vintages.

| Method | Selection MAE | Later 28-day MAE | Later MAE with 5-day data lag |
|---|---:|---:|---:|
| Four-week weekday mean | 39.0159 | 48.9235 | 48.9235 |
| Previous CatBoost MAE | 39.8656 | 51.3512 | 51.6429 |
| Relative-residual CatBoost MAE | 38.5408 | 48.3937 | 49.7415 |

The new candidate improves the previous CatBoost, but its 1.22% selection gain
does not pass the 2% production gate on this panel. It also loses to the mean
when availability slips to five days. Later city-total daily MAE is 926.75 for
the new candidate versus 889.07 for the baseline. This change does not claim a
stable baseline victory and does not force CatBoost into published forecasts.

All 26,460 experiment predictions were checked for source-label alignment,
rounding, metrics and refit cutoffs. The implementation is checked against an
independent numerical fixture generated from the frozen experiment before the
production change, plus a replay of its 1,764 selection predictions.

Data checksum: `218652afd9099fad98e2150b3135ff081dd6987a52afbb8e0cea39240e93fab2`.
Original study implementation: `5948c7fc2467a1ff1c226435fd252692cd9b4914`
with the separate frozen offline research script. The complete local research
artifacts are in `output/catboost-study-20261205` alongside this checkout.

References: [CatBoost regression objectives](https://catboost.ai/docs/en/concepts/loss-functions-regression)
and [Pool weights and baselines](https://catboost.ai/docs/en/concepts/python-reference_pool).
