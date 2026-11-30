# Adapting the project to another event dataset

This guide starts with a local CSV experiment. It reuses the existing preparation,
feature and model code without changing the NYC deployment. A complete scheduled
service for another source is a separate integration step described below.

## Choose the smallest useful scope

| Goal | Entry point | Required changes |
| --- | --- | --- |
| Inspect the workflow | Bundled synthetic example | Install the pinned Python environment |
| Compare models on another event export | nyc311.modeling.example with your CSV and coverage file | Map identities, timestamps, area labels and categories |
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
| categories | Ordered selected categories, excluding the automatic OTHER group |
| start_date and end_date | Inclusive calendar bounds of the panel |
| complete_dates | Dates for which a complete export has actually been established |

Every configured area and category combination appears on every panel date.
OTHER is included for each area even if it has no events. Categories and areas
must be nonempty, distinct labels and must match the CSV exactly. Do not put
OTHER into categories because the application adds it itself.

An absent event can mean zero only for a complete date. Do not create
complete_dates by looking at which dates have CSV rows. Confirm source coverage
through export counts, pagination records or another source specific method.
The generic adapter retains observed_count on incomplete dates and leaves
request_count missing.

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
small example settings, then evaluates only the selected candidate on the later
holdout. It is an entry point for an inspectable experiment, not a replacement
for the production six month evaluation profile.

Read report.json for the actual configuration, source hashes, code revision,
dirty checkout status and split dates. The command uses two validation folds of
seven days and a separate final seven day holdout. CatBoost uses 40 iterations,
depth 4 and one CPU thread in this example. Production model settings remain in
the normal configuration files. Changing experimental settings requires a new
recorded experiment and an untouched evaluation period.

The output includes panel.csv, validation.csv, holdout.csv, forecasts.csv and a
static index.html. Forecasts are integer counts per group. The default example
uses a two day admission lag, so the target lies three days beyond the final data
date. Read this effective horizon before interpreting an error or forecast.

## 4. Know what is still specific to the original application

The internal panel retains borough and complaint_type_group as compatibility
column names. In this CSV experiment those columns hold your area and category
labels. The features still use United States federal holidays. Another timezone
does not change that holiday calendar. Adapt nyc311/preparation/feature_engineer.py when
those calendar assumptions do not fit your use case.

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
