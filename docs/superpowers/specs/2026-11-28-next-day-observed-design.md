# Next-day observed requests

The user approved separating display availability from model admission and explicitly
prohibited starting Jenkins. Yesterday's fetched counts must appear as provisional;
only observations passing the existing maturity checks can enter training or scoring.

The defect is in `pipeline/refresh.py`: both fetching and cache validation use the
maximum of the publication lag and maturity age. Production therefore stops at D-2.
Dataset building, evaluation and presentation already separate provisional counts.

## Approach

Use `source_completed_lag_days` for the fetch and snapshot boundaries (production: D-1).
Keep `maturity_days`, separated reads, hourly coverage and revision checks unchanged.
Retain the existing frozen snapshot → dataset → evaluation → frontend flow.
Reducing maturity to one day would admit unchecked labels; a separate observation
store would duplicate the existing provisional-data mechanism. Neither is needed.

Success means the real local pipeline displays yesterday's fetched count with null
actual/error metrics, then admits it after successful separated checks while keeping
the original forecast unchanged. Incomplete reads remain unavailable. Dates use
America/New_York; current-day counts are excluded.

Review clarification: the provisional tail must not consume the admitted history
budget, and a rapid retry after a large revision cannot promote data before the
next separated read. These enforce the existing training-window and stability
contracts while expanding observation availability.

Work stays in the current checkout on a fix branch. Tests use native MongoDB with
the reserved test database prefix and fixture source data. No Jenkins calls or builds.
