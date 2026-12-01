# Comparing seasonal and level forecasts

The original v1.0.0 study tested two weekday baselines and CatBoost. Subsequent
pre-submission feedback suggested a mean of the last 28 available calendar days.
That suggestion followed inspection of the original holdout. The extended comparison is therefore
exploratory. Its later period must not be presented as an untouched independent
test. The original source release and reports remain available.

`rolling_mean28` uses the 28 consecutive complete dates ending at the declared
cutoff. It does not filter by weekday. It fails on missing, duplicate or invalid
observations instead of silently changing the window. The common output policy
rounds nonnegative counts once. The model is a baseline, so CatBoost must improve
on the best enabled baseline by the configured margin.

Enable it explicitly in the coverage experiment configuration:

```json
{"extra_baselines": ["rolling_mean28"]}
```

The NYC production candidate set is unchanged. The event experiment configuration
uses the neutral `event-count-features-v2` and `event-count-features-v3` schema names.
Legacy NYC schema names remain valid for existing models. An equivalence test
checks that the neutral name preserves the same feature values.

The archived two repository example can be reproduced with its original coverage.
For the extended comparison, copy that coverage into a new file and add the extra
baseline option. Do not edit the archived export or its manifest.

## Paired uncertainty

```text
python -m event_forecast compare --predictions run/holdout_comparison.csv --candidate catboost_mae --reference weekday_mean4 --output comparison.json
python -m event_forecast compare --predictions run/holdout_comparison.csv --candidate rolling_mean28 --reference weekday_mean4 --output level_comparison.json
```

The comparison matches every group and date and checks that observed counts agree.
It forms the daily mean difference in absolute error, candidate minus reference.
It resamples circular blocks of seven consecutive dates, with all groups retained
together. The fixed default is 10000 replicates and seed 42. The percentile interval
is conditional on these forecasts and this comparison. It does not correct a
candidate set chosen after inspecting outcomes. Fourteen or 28 days provide few
nonoverlapping blocks. A 14 day holdout contains only two seven day blocks.
The report records blocks per resample and the number of distinct bootstrap
differences, rounded to 12 decimal places to remove floating point artifacts.
Nonstationarity and unobserved revisions remain limitations.

For the retained two repository GitHub holdout, the level model minus the weekday
mean has an MAE difference of -1.25, with a 95 percent interval from -2.2143 to
-0.2857. The 10000 replicates have only 53 distinct values. Exclusion of zero does
not remove the post hoc design limitation or provide independent confirmation.

The procedure follows the fixed block resampling convention described in the
[arch documentation](https://bashtage.github.io/arch/bootstrap/generated/arch.bootstrap.CircularBlockBootstrap.html).
The implementation uses NumPy and does not add arch as a dependency.

## Repository and category example

The supplied repository list has ten public Python projects. The category policy
maps labels to bug, enhancement, docs and other. The first matching category wins.
This gives one category per issue and avoids double counting. Case is ignored,
but aliases otherwise match exactly. Labels and the applied policy are archived
separately so the categorization can be audited.

Labels are observed at extraction. They may have changed after issue creation.
This demonstrates a two dimensional panel and an executable retrospective study.
It is not a reconstruction of triage information available to historical forecasts.
An operational study of label categories would need retained label revisions or
snapshots gathered prospectively. More series do not by themselves establish
forecast utility or external adoption.

Recent issues can initially fall into other before maintainers assign labels.
The two day availability delay does not establish label maturity. The scheduled
ops job therefore uses totals per repository with a fixed issue category from
v1.1.1. The archived categorized example remains an extraction time analysis.
Each GitHub export rereads the full requested window. It does not track revisions
or apply the NYC source stability admission rules.

```text
python -m event_forecast export-github --repository python/cpython --repository pandas-dev/pandas --start 2026-05-01 --end 2026-10-31 --category-policy examples/github_categories_policy.json --experiment-config examples/github_level_experiment.json --output github-export
python -m event_forecast example --events github-export/events.csv --coverage github-export/coverage.json --output github-results
```

Add the other repository arguments from `examples/github_repositories.json` to
reproduce the larger collection. Query results can change. Use archived input
for numerical reproduction and a new output directory for each fresh export.
