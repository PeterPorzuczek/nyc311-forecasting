# Application tasks and code map

Run application commands from the repository root with its Python 3.12 environment.
`main.py` selects a task and passes its options to the existing implementation.
It does not run other tasks implicitly except for the documented `model` and `run`
workflows. Nonzero stage exit codes stop the local sequence.

## Responsibilities

| Package | Owns | Main entry points |
| --- | --- | --- |
| `nyc311/ingestion` | Source reads, historical import, pagination, revisions, coverage, admission and snapshots | `service.Ingestor`, `nyc311_scraper.NYC311Scraper` |
| `nyc311/preparation` | Aggregation into daily counts, explicit missing labels and feature construction | `dataset_builder.DatasetBuilder`, `feature_engineer.FeatureEngineer`, `event_panel.prepare_event_panel` |
| `nyc311/modeling` | Baselines, CatBoost, validation, selection, artifact loading, prediction, diagnostics and evaluation | `prediction.Predictor`, `validation.make_model`, `evaluation.evaluate` |
| `nyc311/frontend` | HTTP endpoints and static browser assets | `app.main` |
| `nyc311/storage` | MongoDB collections, fenced leases and recoverable writes | `mongo_client.MongoDBHandler` |
| `nyc311/core` | Configuration, dates, manifests, atomic files and shared stage arguments | `common.Config`, `manifests`, `stages.entry` |

`nyc311/workflow.py` coordinates scheduled fetch and model tasks. `nyc311/local.py`
coordinates the initial import sequence. Jenkins schedules, runtime setup and
frontend deployment remain in the separate operations repository.

## Commands

| Command after `python main.py` | Behavior |
| --- | --- |
| `fetch --config config/production.json` | Admit current data. A current admitted snapshot is reused without an API request. |
| `seed --run-id RUN --start-date YYYY-MM-DD --end-date YYYY-MM-DD --config CONFIG` | Import a historical interval and emit an ingestion manifest. |
| `prepare --run-id RUN --input-manifest RUN:ingestion --config CONFIG` | Build daily counts, labels and features for the frozen snapshot. |
| `model --snapshot-id SNAPSHOT --training-policy auto --config config/production.json` | Prepare the supplied admitted snapshot, select or reuse a model, publish and evaluate. |
| `front --config config/production.json --port 30130` | Serve completed results and browser assets. |
| `run --run-id RUN --start-date YYYY-MM-DD --end-date YYYY-MM-DD --config CONFIG` | Execute seed, prepare, predict and evaluate in order using the current interpreter. |
| `daily --run-id RUN --config CONFIG` | Explicit incremental ingestion, including overlap and source reconciliation. |
| `predict --run-id RUN --input-manifest RUN:dataset --training-policy auto --config CONFIG` | Predict from an explicit dataset manifest. |
| `evaluate --forecast-run-id RUN --config CONFIG` | Attach available observations and mature evaluation labels. |
| `verify --snapshot-id SNAPSHOT --forecast-run-id RUN --config CONFIG` | Verify publication completeness and lineage. |
| `healthcheck --config CONFIG` | Check MongoDB. API probing and write probing are explicit options. |
| `example --output ../example-result` | Run an isolated synthetic example with no database or API. |
| `backfill-error-range --model-id MODEL --run-root DIRECTORY` | Inspect historical error evidence. Writes require `--apply`. |

`fetch` is the scheduled freshness workflow. `daily` is the lower level incremental
ingestion command. They keep their earlier behavior and should not be interchanged.
The `--resume` option applies to seed, daily, prepare, predict and run. Use the same
run identifier, configuration and source parameters when resuming.

The historical tuning scripts live in `nyc311/modeling/experiments`. They are
specific to the frozen November 2026 experiment and are not scheduled tasks.
Run them as modules only when reproducing that protocol at its original revision.
Moving source files changes implementation hashes. Old experiment checksums must
not be overwritten to make a later checkout appear identical.

## Upgrade and compatibility

Update the operations repository first. Its runtime uses `main.py` when available
and falls back to the previous scripts for older pinned application commits.
Then update the application revision. Job names, schedule, parameters, snapshot
handoffs and output report files remain unchanged. The frontend launcher can stop
an owned old frontend and start a release through `main.py front`. The ownership
checks still verify the PID, process creation time, executable and script path.

Earlier scripts map to these commands:

| Earlier entry | Current entry |
| --- | --- |
| `main_fetch_period.py` | `main.py seed` |
| `main_fetch.py` | `main.py daily` |
| `main_transform.py` | `main.py prepare` |
| `main_prediction.py` | `main.py predict` |
| `main_evaluate.py` | `main.py evaluate` |
| `main_healthcheck.py` | `main.py healthcheck` |
| `main_refresh.py fetch`, `model`, `verify` | `main.py fetch`, `model`, `verify` |
| `presentation/app.py` | `main.py front` |
| `scripts/run_local.py` | `main.py run` |
| `python -m scripts.research_example` | `python main.py example` |

The refactor needs no database migration or model retraining. The trusted model
loader maps the previous Config, FeatureEngineer and model module paths to their
current locations. Configuration, feature schema, dependency version, checksum
and artifact directory checks still run before loading. Pickles remain trusted
local artifacts and must not come from untrusted sources.

`tests/test_legacy_artifacts.py` compares predictions against baseline and CatBoost
artifacts created by the previous layout. `tests/test_pipeline.py` runs the full
CLI sequence with a fixture API and native MongoDB, including resume. Ops tests
exercise both CLI generations and frontend deployment. These checks do not modify
the application database.
