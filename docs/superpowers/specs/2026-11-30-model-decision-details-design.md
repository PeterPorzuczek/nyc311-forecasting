# Saved model selection details

The user wants Model & publication details to explain which algorithm produced a forecast and how it was selected, with additional saved diagnostics only where needed. Existing Mongo records already persist the selection, candidate validation results and model metadata, including reused models. Expose a compact read-only view of those records; do not duplicate console output, invent a decision transcript, train models or rewrite historical forecasts.

Show the algorithm's readable name and stored identifier, explain the saved selection reason, show each evaluated candidate's selection MAE and outcome, separate holdout evaluation from model selection, and identify the selection run, model reuse, training range and publication. Explain that CatBoost is a candidate and is not necessarily the selected model. CatBoost's threshold applies against the best valid baseline; no validation history means an explicit unavailable state, not zero scores. The whole model record describes the published model across all groups, irrespective of view filters.

The API resolves only the publication's model_id and selection_run_id, including old selection runs for reused models. Return an allowlisted compact payload; omit artifact paths, serialized models, raw exception strings, per-row validation records and console dumps. No additional training persistence is necessary because the audit already exists. Older records without metadata remain viewable.

Implementation choice: a pure presentation module derives readable text from saved facts; app.js renders it using textContent in the existing collapsed section. A narrow Python helper retrieves sanitized stored metadata. Keep mobile cards, dates, routing and the gateway's existing app.js/router adapter anchors compatible. No external dependencies, production database writes or Jenkins builds.

Alternatives considered: raw console capture would duplicate existing diagnostics and expose irrelevant implementation data; merely renaming the chosen model would still hide why CatBoost did not win. The compact saved selection record directly addresses the user's delegated diagnostic decision.
