# Tomorrow Outlook Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement the approved design inline, followed by one independent whole-branch review.

**Goal:** Ship the approved tomorrow-first frontend and deploy it through the front job only.

**Architecture:** Add a lightweight production forecast calendar endpoint, retain the existing full-result endpoint, and serve a small native JavaScript module and CSS. Fetch only the selected run and matching-weekday comparison candidates. Keep pure selection/aggregation logic separate for meaningful Node tests.

**Tech Stack:** Existing Python HTTP server / MongoDB; browser-native JavaScript modules; pytest, Node test runner and local Playwright QA.

**Spec:** ../specs/2026-11-29-tomorrow-outlook-design.md

## Global constraints

No forecast or observation mutations; no fetch/model builds. Explicit reserved Mongo test databases only. Tomorrow uses America/New_York. Full results always shows all boroughs and starts collapsed. Preserve old API/deployment contracts.

## Review focus

New York midnight/DST and missing tomorrow; multiple versions and history beyond 100 runs; incomplete/revised observations and zero denominators; racing requests/optional history failure; full-table/mobile behavior after changing date and location. Tests below cover each.

### Task 1: Calendar and HTTP assets

- [x] Add native Mongo tests for `get_calendar(db, now=None, business_timezone='America/New_York')`: complete production only, all dates/versions, lightweight response, deterministic ordering, timezone boundaries and empty database. Verify RED.
- [x] Implement calendar response `{today, tomorrow, timezone, refresh_at, runs}`; each run has `run_id`, `target_date`, `issued_at`. Factor handler creation for HTTP tests; serve only explicit index/CSS/JS/module paths, with no-store responses. Existing results/health remain unchanged.
- [x] Run targeted pytest and asset/HTTP checks. Expected: all pass.

### Task 2: Approved frontend

- [x] Add Node behavioral tests for pure date/version selection, scope totals, null/zero observations, same-weekday matching, group coverage and four checked comparisons. Verify RED.
- [x] Implement `nyc311/frontend/outlook.mjs` helpers; use the approved preview's HTML/CSS layout in `nyc311/frontend/index.html` / `nyc311/frontend/styles.css`; implement data loading/rendering in `nyc311/frontend/app.js`.
- [x] Add abort/generation protection, recoverable errors, remembered borough, explicit missing-tomorrow state, history dates and versions. Refresh calendar/data on focus and periodically while visible. Optional comparison failures must leave the primary forecast usable.
- [x] Keep full results collapsed on target changes, all-borough rows/cards and existing diagnostics in secondary details. Verify Node tests and browser interactions at 320–1280px, including delayed responses and empty/failure states.

### Task 3: Review and deploy

- [x] Run complete native-Mongo pytest suite, Node tests, Ruff and diff checks; visually verify mobile/desktop. Update README validation commands.
- [ ] Obtain an independent review of the complete branch, resolve substantive findings with regression checks, publish and merge the PR.
- [ ] Queue only nyc311-front pinned to merged application commit, verify success artifact, public assets/health/data and live mobile/desktop behavior.

## Review resolution before publication

The independent review found two substantive issues. Expired calendars are now invalidated before a midnight refresh and after refresh errors; the API provides a DST-aware midnight deadline, with regression checks for automatic rollover and returning within one minute of midnight. Historical fetch failures are isolated per date, preserve successful comparisons, and expose partial history with explicit dates and retry. Cancellation still propagates.

Final local evidence: 104 pytest tests, nine Node tests, Ruff and browser QA all passed. Deployment evidence will be recorded in the ignored artifacts directory after the front job completes.
