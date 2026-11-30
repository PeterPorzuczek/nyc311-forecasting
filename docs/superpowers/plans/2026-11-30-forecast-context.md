# Forecast context, accuracy and heating implementation plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task by task.

**Goal:** Make the published count immediately visible, distinguish today's fallback, expose honest uncertainty and checked historical accuracy, and separate heating in subsequent model cycles.

**Architecture:** Keep the existing root-mounted Python/JS application and gateway contract. Persist bounded empirical error summaries with model metadata; serve a bounded accuracy summary from published forecasts and accepted evaluations. Version category coverage and adapt legacy OTHER labels when evaluating against the new category split.

**Tech Stack:** Python, MongoDB, native ES modules, SVG, pytest, Node tests, Playwright Chromium/WebKit.

**Spec:** The user's requested review points 3 through 6 and explicit approval to introduce Heat / hot water from the next cycle. Existing publications and their numerical forecasts remain immutable.

## Constraints and design decisions

- A compact publication notice stays above the visible dated forecast count; Today’s forecast uses the server's New York calendar.
- Show an indicative backtest error range, never pretend WAPE is a prediction interval. Use complete holdout dates of the selected model, scope-specific aggregate errors, minimum 20 dates, and explain the reconstructed test horizon and absence of guaranteed future coverage. Missing evidence means explicit unavailable text.
- History shows selected-date signed total error and aggregate WAPE/MAE over up to 90 recent calendar days. Include only complete accepted observations and production forecasts issued before their target date; use the newest eligible version once per date. Distinguish total error from group WAPE. Filters scope the metrics and OTHER across different mappings is not mixed.
- Add HEAT/HOT WATER in production config with mapping v2. Persist category keys; existing publications retain v1. Recombine v2 heating plus OTHER for v1 evaluations; never compare old broad OTHER against new reduced OTHER.
- New mapping forces a compatible model refit on the next normal pipeline cycle. Deploy only frontend now; do not manually start fetch or model.
- Preserve integer forecasts, routing, observed admission, iPhone select fix, and absence of typographic dashes.

## Tasks

- [x] Add tested empirical range builder, persistence/public projection and bounded optional artifact backfill.
- [x] Add tested category mapping compatibility for labels, versioned run coverage and production heating config.
- [x] Add tested bounded accuracy API with prospective publication selection, complete observation checks and explicit scope.
- [x] Implement compact waiting state, visible date/count/range, Today label, historical accuracy UI and version-aware heating filters/icons.
- [x] Verify pure/unit/integration tests, mobile and desktop Chromium/WebKit, gateway contract; review changes.
- [ ] Merge reviewed code, deploy pinned frontend commit, verify live response and layout; confirm other jobs unchanged.

## Review focus

Missing/duplicate groups must not look like totals. Provisional counts must not enter accuracy. Multiple versions cannot count twice. Older OTHER cannot lose heat in evaluation. Missing old range artifacts cannot block publication. Fixed date links must not silently fall back. Range evidence must precede publication.

## Execution ledger

Initial inspection: historical artifacts retain holdout rows on disk, but Mongo stores only aggregate metrics. Current front requires exactly six categories; evaluator currently matches categories by name without mapping awareness. Both need changes before the heating split is safe.

Verification: 117 Python tests passed against isolated native MongoDB, including complete evaluation/revision behavior and dry-run/idempotent range backfill. 35 Node tests passed. Existing full browser regression and new Chromium/WebKit checks passed at 320, 390 and 1280 pixels; the main count is above the fold and the icon/select gap stays 10 pixels. Gateway adapter contract passed. Fresh reviewer approved with no Critical/Important findings; added their suggested delayed accuracy-response checks.

Deployment preparation: fetch/model job defaults both track main and config/production.json. Only frontend is to be triggered. Existing server model selection nyc311-model-20261126 has its 28-day holdout JSON, so range metadata can be supplemented after the verified frontend checkout is deployed. Older publications without saved artifacts explicitly show range unavailable.
