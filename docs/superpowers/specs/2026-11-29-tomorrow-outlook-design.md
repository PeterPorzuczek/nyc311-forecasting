# Tomorrow-first outlook

The user approved the interactive Tomorrow / History preview and requested implementation and frontend deployment. The forecast for the next New York calendar day is the primary product; history provides context rather than a prominent model-error dashboard.

- Tomorrow means the exact next date in America/New_York. Missing publication must be explicit, never replaced by an older forecast.
- Remember the selected borough. All NYC aggregates the borough/category rows into six categories; individual boroughs show their six categories.
- Compare tomorrow's forecast with the most recent checked matching weekday available among published production forecasts. Show its date explicitly; find up to four comparable checked weekdays. Missing or incomplete observations cannot become zero or a comparison baseline.
- History selects a forecast target date, retains the borough, and displays forecast/observed for the same day. Provisional data remains visibly provisional. Default history selection is the latest available date before today (today if no earlier date exists).
- Completed production versions remain accessible in model/publication details; choose the latest issue by default. The existing prediction-results API remains compatible.
- Under Same weekday history, Full results contains the original all-borough table for the selected target date, with forecast, observed and admission status. It starts collapsed and collapses on date changes. Keep desktop rows and mobile cards, including in this section.
- Model details and diagnostics remain available but secondary. No training, forecast, evaluation or ingestion behavior changes.
- Match the accepted preview in English. Production reads live data, never the preview's fixed dates or snapshot. No new production dependency or frontend build system.
- Deploy only nyc311-front after local checks and review; verify the public site and the pinned application commit.

The user rejected a long multi-run list, a date picker as the entire solution, and an error-focused heatmap. The accepted approach concentrates on tomorrow's quantities and a small, optional historical context.
