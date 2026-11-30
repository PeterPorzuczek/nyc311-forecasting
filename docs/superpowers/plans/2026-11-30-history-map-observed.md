# Accepted observations in the historical map

Request: the History map should also show observed counts once validation is accepted.

Design: retain forecast circles and primary counts. Add clearly labelled Observed secondary counts on borough labels, the selected-scope summary, category breakdown and unknown-borough line. Read only `observed_count` values whose entire requested borough/category scope has `label_status=admitted`, through the existing strict `measure` helper. Provisional, missing, invalid or duplicated rows must never produce checked totals; valid zero is visible. Labels explain that observed values passed admission checks. Tomorrow remains forecast-only. Filters and the historical table retain their existing behavior.

Implementation (executing-plans inline, one final fresh review):
1. Browser regressions for admitted history, provisional/mixed data, zero, filters, category summaries, Tomorrow cleanup and mobile label geometry. Observe failure before implementing.
2. Add safe DOM output and responsive styles, preserving SVG circle scale and accessible borough actions. Verify browser/Node suites and Apache adapter compatibility.
3. Review, commit and merge; deploy the frontend-only correction to the previously authorized frontend release. Verify the live historical date, accepted values, provisional suppression and mobile layout. Do not run data/model/infrastructure jobs.

Review focus: exact acceptance scope, no provisional totals labelled checked, zero versus missing, filter/mode transitions, borough label overlap and prefixed routes.
Ledger: artifacts/history-map-observed-progress.md.
