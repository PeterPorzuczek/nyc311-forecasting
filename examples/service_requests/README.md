# Synthetic service request fixture

This is an invented fixture for testing the research workflow. It is not NYC data,
an observed support service, or a benchmark of real forecast accuracy.

The CSV contains 348 distinct event identities from 1 January to 25 March 2026.
There are 84 complete dates. TEAM_A has 2, 3, 2, 4, 1, 0 and 0 Access events from
Monday to Sunday. TEAM_B has one additional Access event on each weekday.
There are no OTHER events. The weekly pattern repeats twelve times.

The accompanying coverage file explicitly declares each complete day. This is
justified because the fixture was constructed in full. A real source needs its
own evidence of completeness. A missing CSV row alone does not establish zero.

Run from the application checkout using the pinned Python environment:

```sh
python -m scripts.research_example --output ../example-result
```

The output directory must not exist. The command reads local files only and does
not connect to MongoDB, Jenkins or the NYC API. It uses the existing seasonal
baselines, CatBoost candidate, chronological validation and integer conversion.
It writes a panel, validation and holdout predictions, the frozen selection,
forecasts, an auditable JSON report and a small HTML result table.

The panel has 336 rows covering two teams and two category groups. The holdout
contains the last seven dates. Model selection is saved before holdout evaluation.
Validation does not receive holdout rows. The saved model is restored locally and
its predictions are compared exactly with the original predictions.
Only load pickle files produced locally or obtained from trusted storage.

Open index.html in the output directory to inspect the four integer forecasts.
It is a static example and does not replace the production viewer.
The example target is three days after the final input date because the configured
admission lag is two days. This illustrates the effective forecast horizon.

To supply another event file, use --events and --coverage with the same schemas.
The event columns are event_id, created_at, area and category. Coverage defines
areas, categories, timezone, start_date, end_date and complete_dates.
The internal panel retains borough and complaint_type_group as compatibility
column names. OTHER is always included. Resolve unknown labels and revisions
explicitly before calling the adapter. The calendar features still use United
States holidays. The example demonstrates reuse of preparation and model code,
not general support for every domain or a second production deployment.

Follow the [adaptation guide](../../docs/ADAPTING_DATA.md) for your own CSV schema,
coverage decisions and the boundaries of a complete source integration.
