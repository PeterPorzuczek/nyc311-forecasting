# History Map and Calendar Implementation Plan

> Execute inline using superpowers:executing-plans, followed by one fresh whole-branch review.

**Goal:** Add the requested History map and monthly date picker, then deploy the frontend.
**Architecture:** A standalone native calendar module emits date selections; app.js owns date, category and borough state. One existing map moves into a collapsed History details element and shares that state with the category table.
**Tech Stack:** Browser-native modules/SVG/popover, Python asset serving, Node tests, Playwright, pytest.
**Spec:** ../specs/2026-11-30-history-map-calendar-design.md

## Global Constraints
No new dependencies or production data writes. Only nyc311-front may be built. Preserve NY tomorrow, cancellation, History versions, mobile cards and all36full rows. Reuse current checkout on feature branch; base a2b6864a3edfdb2284d212382a93a4283431a5c8.

## Review Focus
Date changes during pending loads must not mix map/table versions. Closed map must resize correctly when opened. Calendar must handle missing months, leap years and year transitions. Category filters must stay visible/resettable when the map is collapsed. Keyboard and narrow/dark layouts must retain usable date choices.

### Task 1: Calendar date arithmetic
Files: nyc311/frontend/calendar.mjs, tests/test_calendar.mjs.
Interfaces: shiftMonth(YYYY-MM, delta)->YYYY-MM; monthGrid(YYYY-MM)->array of ISO date strings or null padding, Monday first.
- [x] Test December/January both ways, leap February, Sunday-start month and empty-cell padding; observe missing-module failure.
- [x] Implement pure UTC arithmetic and run Node tests; expect pass.

### Task 2: Integrate History map and picker
Files: nyc311/frontend/{calendar.mjs,app.js,forecast-map.mjs,index.html,styles.css,map.css,app.py}, tests/{check_outlook_browser.cjs,test_forecast_calendar.py}, README.md.
Interfaces: mountCalendar(root,{onSelect})->{update({dates,selectedDate}),close()}; map.update accepts mode with Tomorrow default and exposes resize().
- [x] Add browser checks for collapsed History map placement, map/table/summary filter equality and reset, date/version changes, calendar highlighting and month/year transitions, dismiss/keyboard and320–1280px; observe failure.
- [x] Replace native select with popover calendar, wire shared filters, move the map and render historical copy/observations. Serve calendar module. Run Node, HTTP and browser checks; inspect screenshots.

### Task 3: Review and deploy
- [x] Run Ruff/diff checks and relevant suites; obtain one independent review and fix substantive issues with regressions.
- [ ] Publish/merge PR, verify merged tree, run only pinned front build. Check public assets, real historical map/table counts, calendar, mobile and unchanged other jobs. Record results in ignored artifacts/history-map-calendar-progress.md.
