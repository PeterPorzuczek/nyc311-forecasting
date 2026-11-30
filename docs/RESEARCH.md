# Research use and reproducibility

The application implements data acquisition, admission, preparation, forecasting,
publication and evaluation. Jenkins definitions and deployment scripts are in
[the operations repository](https://github.com/PeterPorzuczek/nyc311-forecasting-ops).
Both repositories are needed to reproduce scheduled operation. The application
commands can also be used without Jenkins.

For a practical recipe using your own event export, read
[Adapting the project to another event dataset](ADAPTING_DATA.md).
The example and checks are maintained on main. Record exact commits for research
instead of depending on a permanent experimental branch.

## Start with a small executable example

Create the environment with Python 3.12 and scripts/bootstrap.py --test. Then run:

```sh
python main.py example --output ../example-result
```

The [synthetic fixture](../examples/service_requests/README.md) requires no API
access or database. It produces 336 daily rows and compares the existing models
on the same panel. The report identifies input and coverage hashes, dependency
versions, chronological split dates, the selection decision, holdout results and
integer forecasts. The output directory must be new so an earlier result cannot
be mistaken for the latest execution.

The example is a software check. Its errors must not be reported as evidence of
accuracy on real requests. Model serialization is checked, but the artifact is
not registered as a production model in MongoDB.

## Reproduce the broader checks

The operations repository provides scripts/research_check.py. It runs both Python
test suites, both linters, frontend tests and this example. Optional native Mongo
tests exercise the real ingestion and persistence code against a local fixture
API. Its report records both repository commits and working tree hashes, so dirty
checkouts are identified instead of being described as released software.

See [the cross repository instructions](https://github.com/PeterPorzuczek/nyc311-forecasting-ops/blob/main/docs/RESEARCH.md).

## Extension contracts

| Boundary | Current contract | Changes needed for another use |
| --- | --- | --- |
| Event adapter | event_id, created_at, area and category become a regular daily panel | Map identity and labels, resolve conflicting revisions and justify date completeness |
| Daily panel | event_forecast exports date, area, category and count | The shared model adapter preserves legacy internal names |
| Missing observations | Unadmitted labels remain missing, observed counts remain separate | Supply a source specific admission policy, never infer complete coverage from absent records |
| Model | fit(panel), then predict(panel, target_date, through) in config.groups order | Register the candidate and review selection policy, dependencies and artifact compatibility |
| Calendar | Explicit timezone and none or us_federal holiday policy | Select none outside the US or add and test a different calendar |
| Publication | Finite nonnegative values become integer group counts before totals | Continuous targets need a different output contract |
| Viewer | Borough geography and NYC request categories | Replace maps, labels and result interpretation |

The event_forecast/panel.py core and compatible NYC adapter accept explicit complete dates. It
deduplicates repeated identities only when their date and group agree. Conflicting
identities fail. Events outside the declared dates or groups fail. A complete
empty day becomes zero. An incomplete day keeps its observed count but has no
training label. This adapter is an independent entry point for offline panels.
It does not replace the production source revision journal or MongoDB snapshots.

The model factory is nyc311.modeling.validation.make_model. Selection policy is in
nyc311.modeling.selection.ModelSelector. A new candidate must be included in the candidate
ordering and policy deliberately. This is a code extension point, not automatic
plugin discovery. Never add a candidate after inspecting the final holdout and
then describe that holdout as untouched. Production snapshots and model artifacts
must be compatible with the same feature and category versions.

## Evidence map

| Property | Executable evidence | Limit |
| --- | --- | --- |
| Missing differs from zero | tests/test_event_panel.py and tests/test_data_time.py | Completeness remains a declared or measured source policy |
| No features after the cutoff | tests/test_models.py and tests/test_data_time.py | Retrospective availability is not a historical source archive |
| Validation precedes holdout | tests/test_models.py and the example report | Separate tuning tools have their own promotion rules |
| Current fetch avoids API work | tests/test_refresh.py | Checks recorded source knowledge, not unseen upstream changes |
| Resume preserves published results | tests/test_pipeline.py::test_full_native_cli_smoke | Requires explicit native Mongo test configuration |
| Wrong snapshot blocks a model run | tests/test_refresh.py | Does not prove controller availability |
| Publication contains integer counts | tests/test_models.py and the native CLI smoke test | Numerical accuracy is a separate question |

## Real data reproduction

The README describes the live Socrata endpoint, dated historical imports and
individual stage commands. Use backtest purpose for past dates. Mutable API data
can differ from an earlier import. Exact historical replay requires the retained
snapshot, model artifact, configuration, both code revisions and dependency locks.
The public repositories do not contain the full production database.

The original local import, later remote cycles and current source revision are
different evidence records. Match snapshot, run, target date and commit before
combining results. Verification controls scheduled deployment, while the running
viewer can already read a completed database publication before redeployment.

## Publication readiness

The original code and documentation are available under the [MIT License](../LICENSE).
Piotr Porzuczek maintains the project. Software questions can be sent to
piotr.porzuczek@ug.edu.pl. Dependencies and external data retain their own terms.
The author's production database is not publicly distributed. The original NYC
records remain available from NYC Open Data, and the synthetic tutorial fixture
is included in this repository.

A software submission should identify the exact release of both repositories.
A release archive and software DOI can provide stable citation. Preserve research
input and result artifacts with their checksums and access conditions.

The prospective thirty day study, independent adoption, resource cost measurements
remain future work. The archived GitHub Issues example demonstrates an additional
real domain through the offline path, not through a second live deployment. Passing local tests does not
establish those results. The synthetic example supports inspectability and a
smoke check. See docs/ADAPTING_DATA.md for the real source reproduction route.


## Retained NYC snapshot replay

docs/results/nyc_snapshot_replay.json reports all three fixed candidates on the
original 36 group snapshot. It uses no new tuning trials. The four weekday mean
reproduces validation MAE 38.716931 and holdout MAE 41.700397. The frozen CatBoost
offset reproduces 38.890873 and 41.377976. The last matching weekday has validation
MAE 48.103836 and holdout MAE 52.012897. The original decision remains unchanged.
The holdout had already been inspected in the earlier study and is not a fresh
independent test. The snapshot is retained privately. Public aggregate metrics
and hashes support audit, while exact raw NYC replay requires that snapshot.
This development replay is distinct from the clean release verification assets.
