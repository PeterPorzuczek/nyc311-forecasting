# Application release 1.2.0

This release packages the changes deployed after version 1.1.2. It improves how
the application interprets NYC records, compares a learned correction with a
simple reference model, recovers interrupted acquisition and explains results.
Use it with operations version 1.1.2. Publishing this release does not launch a
new import or replace historical forecasts.

## From a changing source to a usable observation

NYC can publish the heating category as `Heat/Hot Water` as well as
`HEAT/HOT WATER`. The new versioned mapping recognizes both. Without that
normalization, heating requests entered Other. New snapshots and evaluations
use the corrected mapping. Original payloads, older snapshots and issued
forecasts retain their original meaning. Configuration identity prevents a
model trained under the old grouping from being silently reused.

The viewer now explains provisional observations using the stored reasons for
admission failure. It can show insufficient age, missing hourly coverage,
outstanding spaced reads and source revisions together. A planned recheck is
shown as a schedule, not as evidence that a job is currently running. A count
that has been observed can therefore be visible without being eligible for
training or scoring. Version 1.1.2 already repaired the low count coverage
incident. This release adds the explanations and source normalization.

## A correction that can still lose to the mean

The production CatBoost candidate learns a relative correction around the
available four week weekday mean. Count features and the residual target use
that level, with a floor of 20, as their scale. Training weights preserve the
absolute count error objective. Prediction restores count units before the
existing nonnegative integer rounding. This helps the shared model work across
groups of different sizes without redefining the selection metric.

The candidate still needs at least two percent lower validation MAE than the
best eligible baseline. It is not selected just because it is more complex.
The historical feature cutoff, chronological evaluation and saved selection
remain in force. Old model artifacts preserve their prediction behavior.
[The study record](catboost_relative_residual.md) includes the method,
retrospective comparisons and cases where the change does not beat the mean.
Those inspected periods are not a fresh independent test. Recent daily total
errors reported by the operator are also not a prospective benchmark.

## Recovery and presentation

Exhausted temporary Socrata transport or server failures now produce exit
status 75 and a structured failure record. The companion operations release
can resume the same ingestion identity after bounded waits. Committed page
checkpoints survive. Permanent responses, invalid data and exceeded rate limit
budgets still stop the chain. Retrying acquisition does not relax admission.

The frontend adds a compact SVG brand, a visible author link, accessible
navigation and layouts for small screens and dark themes. Tomorrow keeps its
location selector beside the map. History groups its location and date controls.
The interface presents the transformation recorded for the actual candidate or
publication, including runs where a baseline wins.

## How this is an MLOps workflow

MLOps connects model development with the recurring work needed to operate a
prediction service. In this application, a trained estimator is only one part
of that service. Source checks decide which observations are usable, snapshots
identify the data, model records preserve the choice and the viewer exposes a
dated result. Later mature observations close the loop by evaluating that same
issued forecast.

Continuous integration runs the tests when code changes. Jenkins executes the
operational cycle from version controlled definitions. Acquisition, model
execution, verification and deployment exchange recorded identities rather
than relying on the latest files in a directory. A failed stage blocks the
next one. Deployment verifies an exact application revision and the requested
forecast run. Reusing a compatible model is different from training a new one,
and neither operation should be inferred merely from a daily schedule.

For teaching, begin with `python main.py example --output ../example-results`.
Read the saved coverage and selection before inspecting the final forecast.
Then compare the [rule descriptions](ADAPTING_DATA.md) with the tests and the
[operations guide](https://github.com/PeterPorzuczek/nyc311-forecasting-ops/blob/v1.1.2/docs/RELEASE_1_1_2.md).
The exercise makes a practical distinction visible: code can execute correctly
while the data are not yet suitable for a scientific conclusion.

This is a focused batch workflow, not a complete organizational MLOps platform.
It does not provide automatic drift based retraining, multiuser governance or
a general service for estimating unreported events. The single operator setup
also does not demonstrate adoption by independent teams.

## Separate Python library

The application still imports its own `event_forecast` directory. It does not
install the separate PyPI distribution as a dependency. The independently
released [event-forecast 0.1.3](https://pypi.org/project/event-forecast/0.1.3/)
therefore remains unchanged. It already contains the integer arithmetic repair
and supports the archived offline examples. It does not include this NYC
relative residual candidate, source admission service or frontend.

A package version bump would not update production. Future integration must
explicitly replace the internal implementation and verify compatible inputs,
configuration, selection and artifact behavior. The shared ancestry and parity
tests are useful evidence of portability, not independent replication.

## Verification and release identity

The published archive for this release is
[DOI 10.5281/zenodo.25151156](https://doi.org/10.5281/zenodo.25151156).
Its 173 files match the tested release source. Citation updates on main do not
move the release tag or change that archive.

Application CI uses an isolated native MongoDB, Python tests, JavaScript tests,
lint and the offline example. The release assets identify the exact tested
commit. Earlier deployment evidence records frontend build 40 and the preceding
successful fetch, model and verification cycle. A release tag records the code
already deployed plus documentation. It does not imply that another model was
trained at publication time.

The DOI `10.5281/zenodo.24727094` identifies version 1.1.2, not this release.
The original study remains archived as version 1.1.1 under
`10.5281/zenodo.24713711`. Its data and metrics are unchanged.
