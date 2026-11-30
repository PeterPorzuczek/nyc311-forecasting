# CatBoost verification â€” November 22, 2026

## Numbered release evidence

The v1.0.0 releases attach fresh verification for exact clean application and ops
commits. They include native MongoDB tests, frontend checks, both Python suites,
the synthetic example and the archived GitHub Issues experiment. Read the attached
report.json, JUnit files and SHA256SUMS.json for the actual status and counts.
Application CI runs native MongoDB on Linux. Ops CI runs on Linux and Windows.
The records below describe older runs and are not evidence for the new version.
See the release assets in both public repositories and the ops docs/RELEASE.md.


Environment: Windows, CPython 3.12.3, CatBoost 1.2.10, MongoDB standalone 8.2.6.
Full pytest run after the changes: **60 passed, 0 failed, 0 errors, 0 skipped**, 108.35 seconds.
Report: `artifacts/catboost-full-junit.xml`; log: `artifacts/catboost-full-tests.log`.
Ruff and pip check passed. Scenario map: [acceptance.md](acceptance.md).

Tests cover real MongoDB, restarting an isolated mongod, the complete HTTP fixture
â†’ CLI â†’ three candidates â†’ integer forecasts flow, and resuming without duplicates.
They also check Poisson scaling, categories, serialization, zeros vs missing data,
feature causality and metrics computed on published values. Fixtures use only their
own randomly named `nyc311_test_*` databases and do not stop the user's MongoDB service.

Real-data results are in [real_run.md](real_run.md). Jenkins and Linux deployment had
not been exercised at this initial stage. Validation does not recreate historical
knowledge snapshots.

An additional test with constant levels of 100 and 3,000 checks scale consistency
and feature robustness to an extra day of data latency. Short target-relative lags
were removed; recent days are measured relative to the actual cutoff.

Batched derived-data writes have a separate test for interruption after partial
feature publication and retry without duplicates. A dataset is not published until
all writes have completed.

During the real backfill, the API interrupted a transfer (`ChunkedEncodingError`).
Bounded retries of the identical request were added. Two new tests verify recovery
of the full page and failure after exhausting attempts, never a false empty day.
The run resumed from its checkpoint after 113 complete days without clearing data.

## November 22, 2026 update â€” tuning and automation

- `ruff check .`: passed.
- Complete suite against native MongoDB: **72 passed**, 127.73 seconds, no skips.
- Report: `artifacts/automation-final-junit.xml`.
- Coverage freshness tests: a complete snapshot requires zero API requests; the next
  day, a gap, partial coverage or a new data revision invalidates that shortcut.
- A transient Windows file lock found in the first run was handled with bounded
  retries of atomic rename. Persistent access failures still fail the operation.
- [CatBoost tuning](catboost_tuning.md): 20 trials without reading holdout rows,
  a frozen finalist, final evaluation and retention of the baseline under the 2% rule.
- Current Jenkins deployment is documented in
  [nyc311-forecasting-ops](https://github.com/PeterPorzuczek/nyc311-forecasting-ops).
  Earlier statements about Jenkins not being tested describe the initial historical run.
