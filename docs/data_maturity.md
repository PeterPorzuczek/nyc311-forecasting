# Observed counts and source maturity

On November 25, 2026, the evaluation of the forecast for November 23 exposed a
source-admission defect. The 10:00 New York ingestion read 4,022 records, mostly
through hour 14 and one in hour 15. It had exhausted the API response, but the
source had not yet published a full day. The former production policy accepted
one full read at an age of two days, so the viewer incorrectly called these labels
“mature”. The original forecast was 12,654 requests.

At the subsequent audit the API contained 9,968 requests across all 24 hours,
including HPD records absent from the earlier read. The local import had therefore
captured only 40.3% of the later published count. The discrepancy against 4,022
cannot be used as a final measurement of forecast error. Against 9,968, the citywide
forecast excess is about 26.9%; that comparison is still provisional.

The selected `weekday_mean4` forecast averages the previous four available matching
weekdays. It is a simple seasonal baseline selected on earlier validation dates.
Its historical validation MAE of 38.72 is a mean per group/day, not a percentage
or the observed error for November 23. Zero validation improvement means the baseline
itself won. The CatBoost candidate did not meet the configured improvement threshold.
No model was tuned using the November 23 outcome during this repair.

## Admission rules

HTTP completion, source publication completeness and label stability are separate.
Every created-date checkpoint now retains counts by local hour across all pages.
The production profile requires two qualified full reads at least 12 hours apart.
For at least `maturity_hour_check_min_count=1000` requests, at least
`maturity_min_active_hours=22` hours must be populated, including hour 22 or 23.
This tolerates the missing spring DST hour. A change greater than
`maturity_max_revision_fraction=0.02` from the last qualified count postpones
admission until a subsequent stable read. Rapid retries do not advance that reference.
They also cannot promote a provisional day immediately after a qualified read saw
a large revision; admission waits for another properly separated read.
Sparse and empty days retain the age and separated-read rules; they are not required
to contain a request in every hour.

These thresholds are explicit operational assumptions. They do not prove that all
agencies have published all records. Stable missing source records can evade them.
Overlap and historical reconciliation remain necessary, and revisions remain versioned.

## Labels, prediction and presentation

The daily refresh fetches through the source publication boundary, independently
of label maturity. In production `source_completed_lag_days=1`, so the next day's
refresh includes yesterday in America/New_York. Previously the refresh incorrectly
used `max(maturity_days, source_completed_lag_days)` and stopped at D-2, delaying
even provisional observations. The same corrected boundary is used to validate
cached snapshots; an older D-2 snapshot cannot suppress the required D-1 fetch.

Counts appear after fetching, dataset construction and evaluation complete; the
frontend does not query the source API live. For requests created November 23,
November 24 can display available counts as `Provisional`, without scored errors.
A subsequent separated reread can admit them on November 25 if all checks pass;
missing hours or large revisions postpone admission. No source count is guaranteed
final. Current-day data is outside this completed-day refresh.

The frozen daily panel stores `observed_count` even for provisional days, while
`request_count` remains null. Provisional observations cannot enter training or
scored evaluation. Forecast evaluation appends `label_status`, `observed_count`,
`label_quality`, `source_observed_at` and `label_as_of_at`. Only admitted labels
populate `y_true` and MAE/WAPE. The viewer chooses the newest source version,
including when an older dataset is evaluated later.

A new dataset/evaluation supersedes the old display but preserves the original
snapshot, old evaluations, prediction values and issue timestamps. A trailing
provisional day moves the training cutoff backward; internal gaps remain errors.
Production targets remain tomorrow in America/New_York.
The snapshot retains up to `max_training_days` of history ending on the last
admitted day, plus the provisional observation tail. Showing yesterday therefore
does not displace an admitted training day or shorten model validation history.

Same-day source updates require a new run with `main_refresh.py fetch --force-refresh`,
followed by transformation and evaluation. An ordinary repeated fetch can still be
a same-day cache hit. Scheduled ingestion continues to reread overlap on later days.
When upgrading after an old D-2 daily ingestion has already completed, use a new
ingestion ID for a same-day refresh and a new model ID if that day's model run was
already initialized against the old snapshot, including a failed run. Original
snapshots and completed forecasts remain immutable. The next day's
normal scheduled run already has new daily IDs; no database migration is needed.
The November 25 admission-policy change altered the configuration hash, requiring
new stage IDs and invalidating models trained under the previous admission configuration.
The November 28 fetch-boundary correction does not change admission settings.
