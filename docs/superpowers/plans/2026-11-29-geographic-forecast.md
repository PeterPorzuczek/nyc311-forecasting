# Geographic Forecast Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans inline, then one fresh whole-branch review.

**Goal:** Deploy the approved Tomorrow map and visible request type filter through the front job only.
**Architecture:** A pure map aggregation module validates complete group coverage; a native SVG component consumes current runs and shared filter state. Existing server asset allowlist serves local geometry/modules/CSS. Existing calendar, run fetching and history contracts remain in place.
**Tech Stack:** Python HTTP/Mongo, browser-native JavaScript modules and SVG, pytest, Node tests and Playwright.
**Spec:** ../specs/2026-11-29-geographic-forecast-design.md

## Global Constraints

No production data writes or fetch/model builds. No new production dependency. Exact NY next day. All 36 rows in collapsed Full results. Geometry only, never preview forecast snapshots, enters production assets. Reuse current checkout on feat/geographic-forecast, base ccb35c13ce10523ceb054a7509730edeb7ef73b4.

## Review Focus

Partial/duplicate/non-integer group coverage must remain unavailable; real zeros and UNKNOWN must stay distinct. Category changes during pending historical requests must not mix totals or baselines. Repeated mode/date changes and midnight failure must not restore stale map values. Category selection must preserve all five comparison labels while borough selection persists. Keyboard and narrow layouts must retain usable map labels without overlapping the legend.

### Task 1: Aggregation and local assets

Files: nyc311/frontend/map-model.mjs, nyc311/frontend/boroughs.mjs, nyc311/frontend/app.py, tests/test_map_model.mjs, tests/test_forecast_calendar.py.
Interface: measure(run, borough='', category='', field='y_pred') -> nonnegative integer or null; categories and boroughNames exports. Geometry module exports features with key/name/path/center/bounds.
- [x] Add literal aggregate tests for city/borough/category, UNKNOWN, zero, missing/duplicate/invalid rows and admitted-only observations. Add HTTP checks for new assets. Run tests and observe missing behavior.
- [x] Implement aggregation; bundle verified projected DCP paths with source documentation and extend asset allowlist. Run Node and targeted pytest; expect pass.

### Task 2: Live map UI

Files: nyc311/frontend/forecast-map.mjs, nyc311/frontend/map.css, nyc311/frontend/index.html, nyc311/frontend/app.js, tests/check_outlook_browser.cjs, README.md.
Interface: mountForecastMap(root,{onBorough,onCategory}) -> {update({run,borough,category,dateLabel,issuedLabel,referenceLabel,referenceValue,comparisonNote})}. App owns async lifecycle and selection; map owns vector rendering only.
- [x] Extend browser checks to require visible live map totals and all five filtered labels, exact city/selected counts, synchronized controls, History return, collapsed 36 rows, keyboard, mobile/legend non-overlap and midnight failure. Observe failure before UI implementation.
- [x] Port the approved layout without fixed data/dates or host-only APIs. Keep the old summary/category table in History; Tomorrow uses map/profile. Filter weekday history consistently. Run browser checks at 320–1280px and inspect mobile/desktop.

### Task 3: Validate and deploy

- [x] Run full reserved native-Mongo pytest suite, Node tests, Ruff and diff checks. Obtain independent review; fix substantive findings with regression evidence.
- [ ] Publish/merge PR and queue only nyc311-front pinned to merged commit. Verify successful artifact, public asset identity/health, real category/location counts, mobile layout and unchanged fetch/model builds.
