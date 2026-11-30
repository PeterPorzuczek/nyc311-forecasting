# Adapting the project to another event dataset

This guide starts with a local CSV experiment. It reuses the existing preparation,
feature and model code without changing the NYC deployment. A complete scheduled
service for another source is a separate integration step described below.

## Choose the smallest useful scope

| Goal | Entry point | Required changes |
| --- | --- | --- |
| Inspect the workflow | Bundled synthetic example | Install the pinned Python environment |
| Compare models on another event export | python -m event_forecast example with your CSV and coverage file | Map identities, timestamps, area labels and categories |
| Operate another live source | Application stage CLIs and a separate ops deployment | Implement acquisition, revision and admission rules, then adapt presentation |

The example and verification commands are optional tools on main. Jenkins does
not call them. There is no separate research branch to keep synchronized.

## 1. Establish what one event means

Write down the event identity, local reporting timezone and target before exporting
data. One target row counts distinct event identities for one day, area and
category. Different identities at the same address are different events.

The CSV adapter expects these exact columns:

```csv
event_id,created_at,area,category
ticket_001,2026-01-05T09:00:00-05:00,TEAM_A,Access
ticket_002,2026-01-05T15:30:00Z,TEAM_B,OTHER
```

Map source columns to these names during export. For example, ticket_id maps to
event_id, opened_at to created_at, support_team to area and issue_type to category.
Keep event_id as text. Assign any source categories you intentionally pool to
OTHER before passing them to the adapter. Unmapped labels are rejected.

An offset timestamp is converted to the configured timezone before grouping by
day. A timestamp without an offset is treated as local time in that timezone.
Resolve ambiguous source timestamp semantics before export.

The adapter deduplicates identities with the same date and group. If one identity
has conflicting dates or groups, it stops. Decide which revision was known at the
experiment cutoff before exporting. This adapter does not infer revision order
and does not supply a historical knowledge archive.

## 2. Declare the panel and complete dates

Start with the existing coverage schema in
[coverage.json](../examples/service_requests/coverage.json). It defines:

| Field | Meaning |
| --- | --- |
| data_kind | synthetic for invented fixtures or user_supplied for your export |
| timezone | IANA timezone used to assign events to local dates |
| areas | Ordered list of accepted area labels |
| categories | Declared category labels |
| groups | Explicit ordered area and category pairs, with no automatic extra group |
| holiday_calendar | none or us_federal, independent of timezone |
| experiment | Recorded split sizes, maturity lag and fixed candidate settings |
| start_date and end_date | Inclusive calendar bounds of the panel |
| complete_dates | Dates for which a complete export has actually been established |

Every explicit group appears on every panel date. Use groups for a new dataset.
Only the bundled data_kind synthetic fixture retains the former default groups
and US calendar for compatibility. Other exports must supply both groups and
holiday_calendar. The GitHub example declares only its two issue groups.
Categories and areas must match the CSV exactly.

An absent event can mean zero only for a complete date. Do not create
complete_dates by looking at which dates have CSV rows. Confirm source coverage
through export counts, pagination records or another source specific method.
The generic adapter retains observed_count on incomplete dates and leaves
count missing.

The example runner requires a completely observed window. It refuses a window
with missing labels. Select a verified contiguous interval, preferably at least
84 days for the bundled small experiment settings. Do not mark a gap complete
just to make the experiment run.

Keep your own files outside the checkout, for example in a sibling directory
called my-event-data. Keep private exports and credentials out of Git.

## 3. Run the comparison

Create the pinned environment using the setup instructions in the README. From
the application checkout and an activated environment, run:

```sh
python main.py example --events ../my-event-data/events.csv --coverage ../my-event-data/coverage.json --output ../my-event-results
```

The output directory must not already exist. This command does not use .env,
MongoDB, the NYC API or Jenkins. It fits the existing three candidates using the
recorded example settings. It saves selection.json before evaluating all three
candidates on the later holdout. The extra scores never alter the frozen selection. It is an entry point for an inspectable experiment, not a replacement
for the production six month evaluation profile.

Read report.json for the actual configuration, source hashes, code revision,
dirty checkout status and split dates. The command uses two validation folds of
seven days and a separate final seven day holdout. CatBoost uses 40 iterations,
depth 4 and one CPU thread in this example. Production model settings remain in
the normal configuration files. Changing experimental settings requires a new
recorded experiment and an untouched evaluation period.

The output includes panel.csv, validation.csv, holdout.csv, holdout_comparison.csv, forecasts.csv and a
static index.html. Forecasts are integer counts per group. The default example
uses a two day admission lag, so the target lies three days beyond the final data
date. Read this effective horizon before interpreting an error or forecast.

## 4. Know what is still specific to the original application

The public event_forecast.panel API and exported CSVs use area, category and
count. The shared model internals retain borough, complaint_type_group and
request_count behind a compatibility adapter. This preserves existing NYC model
artifacts. Set holiday_calendar to none to disable US holiday indicators. Timezone
and holiday policy are separate settings. The default NYC calendar is unchanged.

The output contract assumes nonnegative event counts. Continuous targets,
additional grouping dimensions and other sampling frequencies need code changes.
The production viewer still uses NYC borough geometry and labels. The static
example table deliberately does not connect to that viewer or its database.

## 5. Promote a source only after the local experiment is useful

Changing endpoint in a JSON file is not sufficient to support an arbitrary API.
Review these boundaries in order:

| Boundary | Implementation to review | Required decision |
| --- | --- | --- |
| Acquisition | nyc311/ingestion/nyc311_scraper.py | Pagination, ordering, retries and source update semantics |
| Source identity | nyc311/storage/mongo_client.py | Unique identities, normalized fields and revision ordering |
| Admission | nyc311/ingestion/service.py and nyc311/ingestion/maturity.py | What proves a completed and sufficiently stable day |
| Snapshot and panel | nyc311/preparation/dataset_builder.py | Group mapping, zero filling and retained source revisions |
| Features and model | nyc311/preparation/feature_engineer.py and nyc311/modeling/validation.py | Calendar, causal inputs and candidate registration |
| Publication and evaluation | nyc311/modeling/prediction.py and nyc311/modeling/evaluation.py | Count contract, issue time, target date and later labels |
| Presentation | nyc311/frontend/ | Domain labels, geography and interpretation of diagnostics |

Use a separate configuration, source identity, database and persistent artifact
directory. Review category and feature version identifiers. An artifact from one
source must not become a fallback model for another source.
Follow the [ops adaptation guide](https://github.com/PeterPorzuczek/nyc311-forecasting-ops/blob/main/docs/ADAPTING_DEPLOYMENT.md)
before introducing scheduled jobs. A new source needs its own ingestion and
recovery tests. A successful CSV experiment alone does not establish that the
source API, revision tracking or production viewer has been adapted.

## 6. Preserve a reproducible experiment

Keep both repository commit identifiers, dependency locks, input and coverage
files, configuration and generated reports. A Git branch is temporary development
state. A paper should identify exact commits or a reviewed release. A working
tree hash can detect unpublished changes, but cannot reconstruct them.

The [research guide](RESEARCH.md) maps implemented properties to tests and explains
which claims still require real deployment measurements.


## 7. Reproduce a real second source

[GitHub Issues](../examples/github_issues_v1/README.md) provides public issue creation
events from CPython and pandas. The archive has explicit UTC coverage and disables
US holidays. The area dimension contains repository names. The category is issue.
It uses the same feature and model implementation as the NYC application.

```sh
python -m event_forecast example --events examples/github_issues_v1/events.csv --coverage examples/github_issues_v1/coverage.json --output ../github-results
```

This command is fully offline after installation. To make a fresh export instead:

```sh
python -m event_forecast export-github --repository python/cpython --repository pandas-dev/pandas --start 2026-05-01 --end 2026-10-31 --output ../github-export
```

GH_TOKEN or GITHUB_TOKEN is optional and is never written to the export. Only
public repositories are accepted. Search queries are split by month and further
split if the 1000 result limit is exceeded. Incomplete results, repeated IDs,
incorrect groups and changed page counts prevent coverage publication. Counts are
checked again after each partition. Export completeness describes the indexed
public records visible at extraction. It cannot prove historical visibility or
preserve issues deleted before extraction. No titles, bodies or user profiles are
retained. A future query may return different data.

Keep the archived event file and coverage file to reproduce the reported numbers.
Do not treat requerying a mutable API as exact reproduction. The supplied synthetic
fixture remains a small smoke check and is not an accuracy experiment.
