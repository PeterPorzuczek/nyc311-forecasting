# Forecast Routes Implementation Plan

> Use superpowers:executing-plans inline, then one fresh whole-branch review.

**Goal:** Include Tomorrow in History and deploy shareable date and rolling-Tomorrow URLs.
**Architecture:** A pure route module parses/serializes view state; app.js coordinates History API navigation with existing request cancellation. The Python asset handler serves the shell only for explicit application routes. Existing calendar gains a Tomorrow shortcut.
**Tech Stack:** Native JS modules/History API/popover, Python HTTP, Node tests, Playwright, pytest.
**Spec:** ../specs/2026-11-30-forecast-routes-design.md

## Global Constraints
No new runtime dependencies, database writes or fetch/model/seed builds. Reuse checkout on feature branch; base ebe7e9de97952ec852ff1fc8db42726f02633e82. Preserve New York dates, all36rows, shared map filters and accessibility.

## Review Focus
Unknown date/version links must not fall back to other results. Shared URLs must override recipient preferences. Popstate during pending requests must cancel stale results. Fixed-date links must remain fixed across midnight while Tomorrow rolls forward. Calendar focus/availability must survive refresh and month boundaries.

### Task 1: Route/date contracts and server entry
Files: nyc311/frontend/{routes.mjs,outlook.mjs,app.py}, tests/{test_routes.mjs,test_outlook.mjs,test_forecast_calendar.py}.
Interfaces: parseRoute(pathname,search)->{mode,date,borough,category,version,rootEntry} or {error}; routePath(state)->URL path/query. historicalDates includes published dates through calendar.tomorrow. selectPublication returns null when an explicit run is missing.
- [x] Add pure route round-trip, invalid-date/filter, Tomorrow/date distinction, explicit-version and calendar range tests; observe RED then implement and run GREEN.
- [x] Test HTTP direct entries /tomorrow,/history,/forecast/date and narrow404 behavior; observe RED then serve only valid route patterns and routes.mjs.

### Task 2: Navigation and Tomorrow calendar
Files: nyc311/frontend/{app.js,calendar.mjs,styles.css}, tests/check_outlook_browser.cjs, README.md.
- [x] Test shared direct entry/reload, preference override, filter URLs, Back/Forward, pending loads, unavailable links, calendar Tomorrow and day rollover. Observe RED.
- [x] Wire state/URL navigation, default History canonicalization and strict unavailable states. Add accessible Tomorrow shortcut and historical tomorrow badge. Run browser/Node tests and inspect desktop/mobile.

### Task 3: Review and deploy
- [x] Run relevant/full suites and Ruff/diff checks, one independent review, one fix pass with regression evidence.
- [ ] Merge verified tree, build only pinned frontend, verify public deep links, filters, calendar, mobile and unchanged other jobs. Record evidence in artifacts/forecast-routes-progress.md.
