# Next-day Observed Requests Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this single task. Steps use checkbox syntax for tracking.

**Goal:** Show yesterday's observations provisionally while retaining admission checks for scoring and training.

**Architecture:** Separate the fetch/cache boundary from maturity age. Reuse existing snapshot, dataset, evaluation and presentation behavior.

**Tech Stack:** Python 3.12, pytest, native MongoDB, fixture NYC311 API.

**Spec:** ../specs/2026-11-28-next-day-observed-design.md

## Global Constraints

- Do not start Jenkins or invoke any Jenkins API.
- Preserve immutable forecasts and existing admission policy.
- Use America/New_York date boundaries and reserved `nyc311_test_` databases.
- Reuse the current checkout; no dependency changes.

## Review Focus

Old D-2 snapshots must not count as current; incomplete D-1 reads must not be shown
as zero; provisional labels must stay out of training and MAE; UTC/New York date
differences must not include the current NYC day; rapid retries must not bypass checks.
Existing incomplete-read, revision and rapid-retry tests cover those gates; the new
refresh lifecycle test covers earlier visibility and subsequent admission.

## Task 1: Decouple refresh availability from maturity

**Files:** `nyc311/workflow.py`, `tests/test_next_day_observations.py`,
`tests/test_refresh.py`, `tests/test_verification.py`, `tests/test_pipeline.py`,
`nyc311/ingestion/service.py`, `nyc311/preparation/dataset_builder.py`, `tests/test_maturity.py`,
`README.md`, `docs/data_maturity.md`.

**Interfaces:** Keep `fetch_current` and `current_snapshot` signatures and output keys.
The snapshot ends at the publication boundary; `data_through_date` remains the last
admitted training day. `get_results` exposes provisional counts without MAE/WAPE.

- [x] Add a regression exercising real ingestion, dataset construction, evaluation and
  presentation: yesterday is visible but unscored, then admitted after a separated read.
- [x] Add old-cache invalidation and NYC date-boundary cases. Run them against the old
  code and verify failures identify the D-2 cutoff, not fixture/setup errors.
- [x] Change both refresh boundaries to `source_completed_lag_days`. Update existing
  current-snapshot fixtures to include yesterday and enough mature history.
- [x] Run targeted tests, then the complete pytest suite and Ruff. Expected: no failures
  or skips with explicit native Mongo test settings.
- [x] Document the next-day display and later admission, review the diff, and commit.

## Review findings

- Reproduced premature admission on a rapid retry after a large revision. Preserve
  provisional status until a qualifying separated read; already admitted stable
  data can remain admitted on a rapid reread.
- Reproduced loss of one admitted training date at the validation minimum. Anchor
  the snapshot's history budget to its last admitted day and retain the provisional
  tail in addition. Verify the full 23-day test window with and without that tail.
- Clarify that a model run initialized against an old snapshot needs a new ID even
  if it failed; snapshot lineage is immutable once the run is initialized.

## Verification

- Initial new regressions: three failures against the former D-2 boundary.
- Targeted refresh, maturity, evaluation and verification tests: 25 passed.
- Review regressions: premature admission and lost training date both reproduced;
  all three review cases passed after the fixes.
- Final native MongoDB/CLI/restart suite: 96 passed, no skips, in 165.46 seconds.
- Ruff and `git diff --check`: passed.
- No Jenkins calls, builds, remote data imports or production database changes.
