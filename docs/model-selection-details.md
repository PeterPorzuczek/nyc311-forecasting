# Model selection details

The expandable Model & publication details section shows the actual algorithm's readable name and identifier, its saved selection reason, the candidate comparison, the original selection run and whether the model was reused. A new forecast does not imply that candidates were compared or the model was fitted again that day.

The server reads the completed publication's exact `model_id` and `selection_run_id`. Existing `models` and `model_runs` records already persist this evidence, so this change needs no extra model logging, historical rewrite or retraining. It returns a compact public projection rather than raw console output, exception text, artifact paths or per-row validation records.

The UI distinguishes three procedures:

- Ordinary selection: choose the lowest selection MAE; a CatBoost candidate must meet the saved improvement threshold against the best valid baseline. Saved tie-breaking order resolves ties.
- Short history: use the previous matching weekday fallback without claiming a full validation comparison or an applied improvement gate.
- Frozen tuning: compare the frozen candidate against the designated development incumbent, then require strictly lower holdout MAE for promotion. This is distinct from ordinary selection.

Missing reasons, winner identities or candidate results are explicitly unavailable. An older model record without a selection reference retains facts attributable to its exact model ID; conflicting recorded references do not get combined. Candidate metrics describe the model's full required group/day validation set, so borough and category filters do not change them. The section remains collapsed by default, with comparison cards on mobile.

Verification on 2026-11-30: **110 Python tests passed** against isolated native Mongo test databases, **30 JavaScript tests passed**, and existing Playwright scenarios plus the new audit checks passed with no page errors. The new section was checked at1280,390 and320px, including reuse, partial records, timezone labels and filter independence. Ruff and diff checks passed. The existing Apache adapter accepts the changed source anchors. An independent review was completed and all findings were addressed with regressions.

The initial implementation did not start Jenkins or retrain the model. The subsequent frontend release includes the Python API and static assets so existing saved records become visible immediately; it requires no production data writes or model job.

Request categories use six distinct decorative SVG icons alongside text in map composition, the selected filter, category summaries, full results and diagnostics. Other requests stays last even when its count is highest; other categories retain their existing ranking. Incomplete diagnostic keys do not prevent valid forecasts and model evidence from rendering. Native filter options keep their text labels for mobile and keyboard accessibility.
