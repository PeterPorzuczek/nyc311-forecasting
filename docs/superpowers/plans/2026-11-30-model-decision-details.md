# Model decision details implementation plan

> Use superpowers:executing-plans inline and one fresh whole-change review.

Goal: explain the actual published algorithm and its saved selection evidence in Model & publication details.
Spec: ../specs/2026-11-30-model-decision-details-design.md
Architecture: read-only model audit projection, pure JS explanation module, existing details section renderer.
Stack: Python/PyMongo, native ES modules, pytest/native test Mongo, Node and Playwright.

Constraints: keep existing forecasting, admission, route and Apache adapter contracts; no training, production writes, new runtime dependencies or Jenkins builds. Reuse the clean checkout on feat/model-decision-details, base a4b802d.
Ledger: artifacts/model-decision-details-progress.md.

Review focus: reused forecasts must resolve original selection records rather than newest models; absent values must not become zeros or false certainty; holdout and promotion gate cannot be presented as ordinary selection; audit data must be bounded and exclude paths/raw exceptions; desktop/mobile and current prefixed routing must remain usable.

1. Add failing native Mongo tests for exact model/selection joins, safe projection, missing/partial records and candidate failures. Implement nyc311/frontend/model_audit.py and add model_audit to get_results. Verify tests against isolated nyc311_test_* databases.
2. Add failing pure JS tests for CatBoost/baseline/threshold/short-history/frozen-promotion/reuse and missing values. Implement nyc311/frontend/model-details.mjs and render readable evidence in existing collapsed details, including a responsive candidate table. Register the new asset in the Python server and browser fixture.
3. Add browser assertions for saved details, whole-model scope under filters and old publications; verify desktop/mobile with no overflow or unsafe HTML. Run appropriate Python/Node/browser checks, Ruff and gateway contract validation. One independent review, regression fixes as needed. Commit and publish the reviewable branch/PR; do not start Jenkins.
