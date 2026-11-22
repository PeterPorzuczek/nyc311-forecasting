# Real NYC311 run — November 22, 2026

The complete pipeline finished: clearing `nyc311_forecasting` at the user's explicit
request for this historical run, full backfill, snapshot, panel/features, model
selection, training, forecast publication to MongoDB and evaluation.
The source was real NYC Open Data; HTTP fixtures are used only in isolated tests.

## Data and completeness

- Range: **2026-05-21–2026-11-20**, 184 complete days.
- **2,021,898 distinct requests**, identified by `unique_key`.
- **6,624 rows** of day × borough × category group: 184 × 36.
- Five boroughs + UNKNOWN, five categories + OTHER; other categories remain part of the city total.
- Categories: Noise - Residential, Noise - Street/Sidewalk, Noise - Commercial, Illegal Parking, Blocked Driveway; all others map to OTHER.
- Raw request count = snapshot request count = sum of panel labels. All 184 days passed ingestion and maturity checks.
- Local database: `mongodb://127.0.0.1:27017/nyc311_forecasting`, MongoDB standalone 8.2.6.
- Run: `nyc311-catboost-6m-20261122`; configuration: `config/local_six_months.json`.
- Configuration hash: `40f657b02d3a1720c87d903f4c481151d73c2cfd5c8a3ccf2e126970d1735a5d`.
- Model code commit: `39c1ffd25f95c692b68b105d22ff902b8d31b74c`.
- Ingestion started: 2026-11-22 19:17:07.346000+00:00; finished: 2026-11-22 20:20:04.596000+00:00.
- Forecast completed: 2026-11-22 20:24:50.173000+00:00; modeling/publication took 245.0 seconds.

| Collection | Documents |
|---|---:|
| `raw_current` | 2,021,898 |
| `raw_history` | 2,021,898 |
| `snapshot_rows` | 2,021,898 |
| `daily_counts` | 6,624 |
| `features` | 6,624 |
| `models` | 1 |
| `model_runs` | 3 |
| `forecasts` | 36 |
| `diagnostics` | 36 |
| `quarantine` | 0 |
| `forecast_evaluations` | 0 |

Three additional source `count(*)` queries were compared with MongoDB:

| Day | API | MongoDB | Result |
|---|---:|---:|---|
| 2026-05-21 | 12,107 | 12,107 | Match |
| 2026-07-04 | 13,149 | 13,149 | Match |
| 2026-11-20 | 11,173 | 11,173 | Match |

A combined `count(*)` query for the entire six-month period timed out and is not
reported as a completed check. Full-import completeness relies on reading every
day through the end of pagination and reconciling raw/snapshot/panel counts.
The source may publish later corrections.

## Simpler model and selection

One shared CatBoostRegressor with Poisson loss used borough/category names, the
calendar, holidays, weekly counts and windows ending at the actual cutoff.
Parameters: 400 trees, depth 6, learning_rate 0.05, l2_leaf_reg 10,
CPU_THREADS=2, seed=42. Earlier per-series models, their residual corrector and
related dependencies were removed. Two simple baselines provided actual reference scores.

Selection validation: **2026-09-12–2026-10-23**, three 14-day folds.
Each target day used labels through target−3, with refits every seven days.
Selection used MAE of published integer counts. CatBoost needed at least a 2%
improvement over the best baseline. Parameters were not chosen on the holdout.

| Candidate | MAE per group/day | WAPE | RMSE |
|---|---:|---:|---:|
| Four-week mean | 38.717 | 12.65% | 88.134 |
| CatBoost Poisson | 44.673 | 14.59% | 97.637 |
| Last matching weekday | 48.104 | 15.71% | 111.786 |

The **four-week mean** was selected with reason `lowest_selection_MAE`.
The best baseline also won the overall comparison. CatBoost trained and evaluated
successfully but had higher error. The published forecast therefore uses the mean
of the last four available matching weekdays for each group. For Monday, November 23,
these were October 26, November 2, November 9 and November 16.

## Separate later test

Holdout: **2026-10-24–2026-11-20**, 28 days and 1,008 observations.
The chosen candidate was frozen before this test. Since the winner was also the best
baseline, there is one result below without counting the same model twice.
CatBoost was not selected using this holdout.

| Model | MAE per group/day | WAPE | RMSE |
|---|---:|---:|---:|
| Four-week mean | 41.700 | 13.23% | 99.193 |

MAE is the mean absolute error for a day × area × category combination. WAPE is the
sum of absolute errors divided by total actual requests. These are errors for the
36 group forecasts, not errors of daily city totals.

## Future forecast

Target: **2026-11-23**, the next local day in America/New_York.
Data through **2026-11-20** implies a three-day horizon from the latest data.
The forecast was published before the target day began.

**Total: 12,654 requests.**

| Area | Forecast |
|---|---:|
| BROOKLYN | 4,250 |
| QUEENS | 2,700 |
| BRONX | 2,646 |
| MANHATTAN | 2,633 |
| STATEN ISLAND | 411 |
| UNKNOWN | 14 |
| **TOTAL** | **12,654** |

All 36 `forecasts.y_pred` fields are nonnegative integers. We apply
`floor(expected_count + 0.5)` per group; totals sum those same rows.
`expected_count` remains a technical model mean in MongoDB. The public API, CSV and
UI expose integer forecasts. Average errors may be fractional because they are
metrics rather than predicted request counts.

Mature labels for November 23 were unavailable on the run date. Evaluation correctly
left future forecasts without observed errors; `no_mature_labels` does not mean zero error.

## Fixes and verification

- A Socrata response transfer failed after 113 days. Retries for `ChunkedEncodingError`
  were added, and ingestion resumed from its checkpoint without clearing the database again.
- Short target-relative lags disappeared under extra data latency. Recent counts now
  use the actual cutoff as their reference.
- Poisson scale was verified: one transformation from log mean to mean, with no double
  exponentiation or confusion between expected counts and raw model output.
- Raw/history/derived-data batches preserve journal semantics, sequence checks,
  checkpoints and recovery after partial writes.
- **60 tests passed**, 0 failures/errors/skips, 108.35 seconds; these include native
  MongoDB, an isolated mongod restart, the full CLI and truncated-response tests.
- Real-result checks verified the artifact SHA-256, model reload, identical means and
  integer predictions, all 36 groups and matching totals.
- The completed pipeline was repeated in resume mode: exit code 0, no increase in
  stored data, models or forecasts; details are in `idempotence.json`.

## Artifacts and limitations

Persistent directory: `C:/Users/pporzuczek/AppData/Local/nyc311/runs/nyc311-catboost-6m-20261122`.
It contains `results.json`, `idempotence.json`, `model_comparison.csv`,
`selection_report.json`, validation and holdout predictions, `forecasts.csv`,
manifests, diagnostics and `results.png`. Verification copies are in the workspace's
`artifacts/six_months/` directory. [Local viewer](http://127.0.0.1:30130/).

Validation retrospectively reconstructs availability from data fetched now, rather
than replaying historical source snapshots. The local profile admits one complete
read of days at least two days old; the default profile requires two reads separated
by 12 hours. Six months do not cover a full annual cycle. There are no calibrated
prediction intervals or additional weather inputs. A real Jenkins controller or
Linux agent had not been exercised at this initial stage; subsequent deployment
verification is recorded in the operations repository.
