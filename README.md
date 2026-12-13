# Daily Event Forecasting

Daily Event Forecasting is an open source framework with an NYC 311 reference
application. The software consists of this application and its
[operations companion](https://github.com/PeterPorzuczek/nyc311-forecasting-ops).
It connects event ingestion, explicit completeness checks, data preparation,
recorded model selection, forecast publication and later evaluation.
The NYC source adapter and live viewer are domain specific. The offline event
interface and GitHub examples provide a starting point for another source.
The separately derived `event-forecast` library shares code ancestry and is not
a runtime dependency of this application.

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25151156.svg)](https://doi.org/10.5281/zenodo.25151156)

The DOI above identifies the v1.2.0 archive. The current release is
[v1.2.0](https://github.com/PeterPorzuczek/nyc311-forecasting/releases/tag/v1.2.0).
[What changed and how the workflow supports MLOps](docs/RELEASE_1_2.md)
explains the production corrections, their verification and the boundary with
the separate Python library.

[Versioned releases](https://github.com/PeterPorzuczek/nyc311-forecasting/releases)
provide source archives and verification evidence. The MIT licensed application
includes the neutral event_forecast preparation API and an offline experiment
interface. The scheduled NYC integration remains under nyc311.

A [real GitHub Issues example](examples/github_issues_v1/README.md) demonstrates
reuse with software project events. It has archived inputs, explicit completeness,
UTC dates and no US holidays. [Related tools](docs/RELATED_TOOLS.md) explain the scope.
The application CI exercises a real isolated MongoDB, including process restart.

The [review extension](docs/REVIEW_COMPARISONS.md) adds an optional 28 day level
baseline, paired uncertainty estimates and label categories across ten repositories.
It explicitly distinguishes experiments designed after review from untouched
holdouts. The production NYC model set remains unchanged.

Start with [setup and execution](#setup-and-execution) to run the NYC application.
Use [another event dataset](docs/ADAPTING_DATA.md) for an isolated CSV experiment
and a guide to the changes needed for a new live source. The
[research guide](docs/RESEARCH.md) describes reproducibility and verification.
These optional tools share main with the application and are not part of the
scheduled production chain.

The pipeline compares one shared **CatBoostRegressor** across boroughs and complaint
categories with two simple baselines: the last available matching weekday and the
mean of the last four matching weekdays. The original profile uses Poisson loss;
the tuned production candidate uses MAE with a relative residual correction
around the four week weekday mean. Chronological validation
selects the model. No separate regression model is fitted for each series.

The real run on November 22, 2026 completed with **2,021,898 requests across 184 days**
(May 21–November 20). `weekday_mean4` won: validation MAE 38.72 versus 44.67 for the
original CatBoost. Holdout MAE: 41.70; WAPE: 13.23%. The forecast for November 23 is
**12,654 requests**, published as 36 integer counts in MongoDB.
See the [historical run report](docs/real_run.md) and [subsequent tuning comparison](docs/catboost_tuning.md).

The target is the number of distinct `unique_key` values by local `created_date`,
aggregated by day × borough × complaint category group. The default panel has 36
groups: five boroughs plus UNKNOWN, five selected categories plus OTHER. The
production profile now uses 42 groups: it additionally separates `HEAT/HOT WATER`
under `nyc311-groups-v2-heat`. The next scheduled cycle rebuilds the snapshot and
trains a compatible model. Older publications retain their original 36 groups;
their OTHER observations recombine the newer heat and OTHER labels for evaluation.
Source: [NYC311 from 2020 onward](https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2020-to-Present/erm2-nwe9).

## Model and integer counts

CatBoost receives borough/category names without manual one-hot encoding.
Features include the calendar, federal holidays and adjacent days, recent observed
counts, weekly lags, 7/28-day means and deviations, and trends. Windows end at the
last available day. Status, closure dates, actual future weather and labels beyond
the cutoff are excluded.

The Poisson model estimates a nonnegative mean, `expected_count`, which may be
fractional. **Published forecasts, `y_pred`, are integers**:
`floor(expected_count + 0.5)` (23.5 → 24). The database retains the mean as a separate
technical field. The UI and CSV expose integer forecasts. Borough and city totals
sum those same integer rows. Selection MAE uses rounded values; metrics for the
unrounded means are stored separately.

Defaults: 90 training days before validation, three 14-day validation folds, a later
28-day holdout, weekly refits and a minimum 2% MAE improvement over the baseline.
The original profile specifies 400 trees, depth 6, learning_rate 0.05,
l2_leaf_reg 10, CPU_THREADS=2 and seed=42. The production profile contains the frozen
tuned candidate described below. Holdout results are reported after validation
selection. CatBoost remains a candidate, not a required winner. Training rows need
at least 28 available historical days to construct count features.

## Setup and execution

All application tasks start at `main.py`. See [the task and code map](docs/TASKS.md)
for the responsibility boundaries, commands and migration from earlier entry points.

```text
main.py
event_forecast/      Neutral panel API, checked GitHub export and offline experiments
nyc311/
    ingestion/       API reads, backfill, revisions and data admission
    preparation/     Daily panels and model features
    modeling/        Candidates, validation, prediction and evaluation
    frontend/        HTTP server, pages, styles and browser code
    storage/         MongoDB access, leases and journal
    core/            Configuration, manifests and shared stage arguments
    workflow.py      Scheduled fetch and model orchestration
    local.py         Initial local pipeline orchestration
    cli.py           Task selection
config/
examples/
tests/
docs/
scripts/bootstrap.py
```

The scheduled tasks are `python main.py fetch`, `python main.py model` and
`python main.py front`. `python main.py run` runs the initial import and forecasting
sequence. Use `python main.py --help` or `python main.py TASK --help` for options.

Python 3.12 and a locally accessible MongoDB instance are required. Python scripts
support Linux, macOS and Windows. Dependencies are pinned in `requirements.lock`.
The examples use a POSIX shell and an activated `.venv` environment.

```sh
python3.12 scripts/bootstrap.py --test
. .venv/bin/activate
cp .env.example .env
```

Set `MONGO_URI`, `MONGO_DB_NAME`, `MODEL_ARTIFACT_DIR` and `RUN_ARTIFACT_DIR` in `.env`.
Keep model and report directories outside the checkout. The database is
`nyc311_forecasting` at `127.0.0.1:27017`; scripts do not clear it automatically.
On Windows, use `py -3.12 scripts/bootstrap.py --test`, then invoke application
commands with `.venv/Scripts/python.exe`. PowerShell is not required.

```sh
python main.py healthcheck --write --probe-api
python main.py run --run-id nyc311-catboost-6m-20261122 --start-date 2026-05-21 --end-date 2026-11-20
python main.py run --run-id nyc311-catboost-6m-20261122 --start-date 2026-05-21 --end-date 2026-11-20 --resume
```

These dates and the run ID identify an existing historical run. A new import needs
a new ID and dates consistent with available data. `--resume` resumes the same run.

`config/local_six_months.json` uses a 184-day modeling window. For the initial run,
it accepts one complete read of days at least two days old. `config/default.json`
requires two reads separated by 12 hours. This is an admission policy, not a guarantee
that source counts are final. Missing/incomplete days do not become zeros. A complete
read of an admitted empty day produces zero for every group.

Production now requires two full reads separated by 12 hours. For days with at least
1,000 requests, admission also checks at least 22 populated local hours, a record in
hour 22 or 23, and a count change of at most 2% from the previous qualified read.
These configurable checks are evidence of stability, not a guarantee of finality.
See [the November 23 data incident and correction](docs/data_maturity.md).

## Individual stages

Use the same configuration and run ID throughout a run:

```sh
python main.py seed --config config/local_six_months.json --run-id RUN --start-date 2026-05-21 --end-date 2026-11-20
python main.py prepare --config config/local_six_months.json --run-id RUN --input-manifest RUN:ingestion
python main.py predict --config config/local_six_months.json --run-id RUN --input-manifest RUN:dataset --training-policy auto
python main.py evaluate --config config/local_six_months.json --forecast-run-id RUN

python main.py daily --config config/local_six_months.json --run-id NEW_RUN
```

Daily ingestion fills gaps, reads overlapping days and changes, and reconciles older
days. The first daily run without history requires `--bootstrap-start`. The target
is the next day in America/New_York. With data through November 20 and an origin of
November 22, the target is November 23: the effective horizon from data is three days.
Once the target day begins, MongoDB's clock also prevents production publication.
Historical experiments require `--purpose backtest` from the start.

Stage CLIs provide `--help`, dry-run/resume controls and stage manifests where applicable.
Resuming a completed run does not fetch a new data revision. `train` performs new
selection; `reuse` requires a compatible artifact; `auto` trains when no model exists
or its refit interval expires. Configuration, library versions and SHA-256 checks
prevent accidental use of incompatible models. Load pickle files only from trusted storage.

## Data, persistence and reports

API requests use explicit limits (20,000 for the local backfill), time/text-key
pagination, complete half-open days and bounded retries for 429/5xx failures.
A limit is not proof of completeness: pages are read until a shorter response arrives.
Standalone MongoDB uses a durable journal and lease, A→B→A history, checkpoints and
sequences that reject delayed writes. Batches of up to 250 records preserve the same
recovery rules. The shared MongoDB service is not restarted.

See [collections and queries](docs/mongo_schema.md), [time and recovery contracts](docs/architecture.md)
and [real-data results](docs/real_run.md). Persistent run directories contain manifests,
data quality reports, model comparisons, validation/holdout predictions, selection
and `forecasts.csv`. Models and reports live outside the repository and must survive
workspace cleanup.

Start the read-only viewer:

```sh
python main.py front --config config/local_six_months.json --port 30130
```

[Open local results](http://127.0.0.1:30130/). Only completed forecasts are displayed.
The interface uses English labels and US English number/date formatting, with
publication times shown in America/New_York. Forecast evaluation waits for mature
labels; `no_mature_labels` does not mean zero error.
The viewer displays provisional observed counts separately from admitted actuals.
With the production profile, the daily refresh includes yesterday in New York.
After fetching, dataset construction and evaluation finish, yesterday's available
counts appear under `Observed requests` with `Provisional` status.
Provisional counts have no scored MAE/WAPE and do not enter training. The actual MAE
and WAPE for a forecast appear separately from its historical validation metrics.

## Tests and automation

```sh
export MONGO_TEST_URI='mongodb://127.0.0.1:27017'
export MONGO_TEST_DB_NAME=nyc311_test_local_$(python -c 'from uuid import uuid4; print(uuid4().hex)')
export REQUIRE_MONGO_TESTS=1
export MONGOD_TEST_BIN=$(command -v mongod)
python -m ruff check .
python -m pytest --junitxml=artifacts/full-junit.xml
```

Tests create and remove only their own random `nyc311_test_*` databases. The restart
test starts a separate mongod with its own port and dbPath. It does not stop the
application MongoDB instance. Results: [verification.md](docs/verification.md).

Automation and deployment live exclusively in
[nyc311-forecasting-ops](https://github.com/PeterPorzuczek/nyc311-forecasting-ops).
The application exposes scheduler-independent commands:

```sh
python main.py fetch --config config/production.json
python main.py model --config config/production.json
```

To reread the source later the same day, use a new ingestion identity:

```sh
python main.py fetch --config config/production.json --force-refresh --run-id SOURCE_REFRESH
python main.py prepare --config config/production.json --run-id SOURCE_REFRESH --input-manifest SOURCE_REFRESH:ingestion
python main.py evaluate --config config/production.json
```

This creates new snapshot and label versions. Existing forecasts are never rewritten.
Rerunning a completed ingestion ID cannot update its data. A provisional trailing
day keeps modeling on the last contiguous admitted day and increases the effective
horizon; an internal gap or excessive staleness still blocks modeling.

Fetch skips the API when today's NYC snapshot contains complete reads through
the configured publication boundary (`source_completed_lag_days=1`, yesterday in
production), an admitted contiguous training prefix within the staleness limit,
and unchanged coverage versions. Fetch availability is independent of `maturity_days`:
trailing provisional days remain visible, while admission still requires sufficient
age, separated reads, hourly coverage and stable counts. The next day runs
incremental ingestion and correction reconciliation. Model refresh requires a current
snapshot, preserves lineage, and publishes integer counts and diagnostics for each
configured group. Repeating a completed run is idempotent. The production profile is
`config/production.json`.

Validation retrospectively reconstructs availability from data fetched now. Six
months do not cover a full annual cycle. There are no calibrated prediction intervals
or weather inputs. The UI can show an **indicative backtest error range**, described
below; it is not a future coverage guarantee. API references: [sources.md](docs/sources.md).

### Forecast context and live accuracy

The dated forecast count appears above the map, including while tomorrow's publication
is pending. A fallback for the current New York date is labelled Today’s forecast.
History includes the selected publication's signed total error and a track record
over the last 90 calendar days. `/api/forecast-accuracy` includes only complete,
accepted observations and the latest production version issued before each target day.
It counts a date once, scopes borough/category filters, and never mixes the two meanings
of OTHER. WAPE sums absolute borough/category errors, while the total difference permits
errors to cancel. MAE is per borough/category/day row; row coverage may change between
publications. Fewer than 28 accepted dates are explicitly labelled early results.

At model training, `error_range` saves a bounded summary of the selected model's holdout
errors. For each city, borough and category scope, aggregate predictions and observations
per date first, then take the nearest-rank 80th percentile of absolute errors. The displayed
range is `max(0, forecast - radius)` to `forecast + radius`. At least 20 complete dates
with unique groups are required. The UI reports the sample dates and reconstructed test
horizon, and warns that this is descriptive historical evidence, not a calibrated 80%
prediction interval. Delayed data, holidays and distribution changes can invalidate future
coverage; intervals must not be inferred from WAPE. See the discussion of forecast
distributions and horizons in [Forecasting: Principles and Practice](https://otexts.com/fpp3/toolbox.html#distributional-forecasts-and-prediction-intervals).

Existing models can be supplemented without changing their forecasts using
`python main.py backfill-error-range --model-id ID --run-root TRUSTED_RUN_DIRECTORY`.
The command is a dry run unless `--apply` is supplied. It verifies the saved model's
selection run, holdout dates and group coverage against its local JSON artifact and
only adds missing range metadata. Missing artifacts leave the range unavailable.

## Tuning with a separate holdout

The [20-trial CatBoost report](docs/catboost_tuning.md) explains error sources, improved
features, parameters and the baseline comparison. The production selector retains
the four-week mean. `production.json` preserves the best frozen CatBoost candidate
for future comparisons. Validation MAE: baseline 38.7169, CatBoost 38.8909.
Holdout MAE: baseline 41.7004, CatBoost 41.3780. The selection threshold was not changed
after viewing holdout results.

## Tomorrow-first frontend

The default view selects the exact next calendar date in `America/New_York`. While that production forecast awaits publication, it shows a schedule notice above the latest earlier publication. The notice identifies the requested next date and the daily 10:00 New York data-collection schedule; recent processing times are indicative, not a publication guarantee. The earlier result retains its original date, weekday and counts and is prominently labeled **Previous forecast**. The rolling `/tomorrow` URL and filters are preserved. Automatic refresh replaces it with the next-day forecast once published; **Check for update** also refreshes manually. With no earlier publication, the schedule notice remains visible. Real network errors still have explicit retry handling. The location preference is stored locally in the browser.

History uses a monthly calendar opened by clicking the date, including published Tomorrow forecasts and a visible Tomorrow shortcut. Orange days have published forecasts; unavailable days cannot be selected. Month arrows cross year boundaries, and keyboard users can navigate with arrows, Page Up/Down, Home/End and Escape. The selected location and category are retained. Completed production versions remain available under **Model & publication details**. **Full results**, below **Same weekday history**, always contains all borough/category rows for the selected date; it starts collapsed and closes when the date changes. Mobile uses cards and desktop uses rows. Existing diagnostics remain in secondary details.

The checked weekday reference uses the latest published version for each prior matching weekday, with the same group coverage and admitted observations. Up to four qualified dates are shown; absent observations remain absent, and provisional data is never a comparison baseline. The visible reference date identifies comparisons more than one week back. If a historical request fails, available checked comparisons remain visible with a partial-history notice and retry action.

`/api/forecast-calendar` provides lightweight date/version metadata, New York today/tomorrow, and `refresh_at` for the next local midnight (including daylight saving changes). The existing `/api/prediction-results` and `/health` contracts are unchanged. The browser fetches the selected run and weekday references only, and refreshes at midnight, while visible, or on return to the tab. A failed refresh invalidates the old calendar, so an expired forecast cannot reappear as tomorrow.

Share links use `/tomorrow` for the rolling next New York day and `/forecast/YYYY-MM-DD` for a fixed date. Query parameters `borough`, `category` and `run` preserve filters and an explicitly selected publication. Direct entries and reloads work; Back/Forward restore the view. Explicit links override local borough preferences. A missing fixed date or explicitly requested version shows an unavailable state without substituting another forecast. `/history` opens the default historical date and `/` retains the local preference before normalizing the URL.

Frontend checks (Node 20+; no Node dependency is needed in production):

```sh
node --test tests/test_outlook.mjs tests/test_map_model.mjs tests/test_calendar.mjs tests/test_routes.mjs tests/test_model_details.mjs
# Optional browser checks with an installed Playwright package and Chromium:
node tests/check_outlook_browser.cjs /absolute/path/to/playwright
```

Browser checks use synthetic aggregate fixtures and intercepted local responses; they do not contact production, MongoDB or Jenkins. Python calendar/HTTP tests use the reserved native Mongo test fixtures described above.

The collapsed **Model & publication details** section identifies the actual algorithm, explains the saved selection decision, and compares candidate selection MAE. CatBoost is shown as a candidate even when a statistical baseline wins. Reused models point to their original selection run, with training history and separate holdout evaluation. Evidence is read from existing `models` and `model_runs` records; no console dumps, extra training or historical backfills are needed. Missing metadata is shown explicitly. The record covers the whole published model and does not change with borough/category filters.

Tomorrow includes an SVG borough map and visible **Location** and **Request type** filters. Both Location selectors stay synchronized. Filtering a type keeps all five borough counts visible, while selecting a location changes its profile and share of the NYC total. The filter also scopes checked weekday comparisons. History has the same map in an initially expanded section above **Requests by category**; its category and location filters update the table and summary too. A reset beside the table restores all categories even while the map is collapsed. The historical and previous-forecast maps show checked same-day observations on borough labels and category rows only after admission; the historical summary can show clearly labeled provisional counts. UNKNOWN counts remain outside the map and are included in city totals. Missing or invalid group coverage is displayed as unavailable rather than zero.

Geometry is bundled locally from [NYC DCP borough boundaries, release 26c](https://data.cityofnewyork.us/City-Government/Borough-Boundaries/gthc-hcne), clipped to the shoreline and projected offline using d3-geo (D3 7.9.0). The SVG paths contain no request locations. The production frontend requires no map SDK, external tiles, CDN scripts, or additional dependencies. [Geometry provenance](docs/borough-map.md) describes the preparation.

## License

The original code and documentation in this repository are available under the
[MIT License](LICENSE). Dependencies and externally sourced data, including NYC
Open Data records and borough geometry, retain their own terms. See the
[geometry provenance](docs/borough-map.md) for the map source.
