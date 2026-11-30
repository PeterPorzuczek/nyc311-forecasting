# Relationship to existing software

This project implements an inspectable daily event study. It does not claim that
the following tools cannot implement the same rules. They solve broader parts of
the problem and can be combined with source specific code.

| Responsibility | Existing software | Scope of this project |
| --- | --- | --- |
| Scheduling and dependencies | [Airflow](https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/overview.html), [Prefect](https://docs.prefect.io/v3/concepts/flows), [Dagster](https://docs.dagster.io/guides/build/assets) | Three Jenkins jobs coordinate four phases and pass exact snapshot and run identities. Admission remains application logic. |
| Experiment and artifact records | [MLflow](https://mlflow.org/docs/latest/ml/tracking/), [DVC](https://dvc.org/doc/start/data-management/data-versioning) | MongoDB revisions, snapshots and stage manifests connect source records to forecasts. These are a small application protocol, not a replacement artifact platform. |
| Data checks | [Great Expectations](https://docs.greatexpectations.io/docs/core/introduction/), [pandera](https://pandera.readthedocs.io/en/stable/dataframe_schemas.html) | The event adapter requires explicit complete dates and distinguishes observed counts from admitted labels. General validators can express these rules, but a study still has to define how source completeness is established. |
| Forecasting and evaluation | [Darts](https://unit8co.github.io/darts/), [sktime](https://www.sktime.net/), [StatsForecast](https://github.com/Nixtla/statsforecast) | Three count candidates share an availability cutoff, chronological selection, a frozen decision before holdout and integer publication. These libraries offer much broader model collections. |

Jenkins was already available in the target environment. It provides visible
stage logs, SCM checkouts, queued jobs, artifact retention and administrator
managed credentials. A cron task can run the same Python commands, but dependency
handling and evidence retention must then be implemented separately. Airflow is a
valid alternative where it is already operated. No speed, cost or reliability
advantage over these alternatives has been measured.

The reusable contribution is the implemented combination of completeness,
availability, revision provenance and selection rules, together with executable
examples and failure checks. It is not a new scheduling or prediction algorithm.
