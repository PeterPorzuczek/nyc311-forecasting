# Models from before the package move

These are trusted synthetic test artifacts created at application commit
`8ad4e2f236c0dc26b761e1ffcdcbcf879928cb00` before moving the Python packages.
They contain no database data. `expected.json` records that revision, the full
configuration, library versions, SHA256 hashes and expected floating predictions.

Both models were fitted to `tests.test_data_time.panel_fixture(config, 40)`.
`weekday_mean4.pickle` contains `models.baselines.SeasonalBaseline(config, 4)`.
`catboost.pickle` contains `models.count_model.GlobalCountModel(config)` with a real
five iteration CatBoost fit and its FeatureEngineer. Pickle protocol is 5.
The target and data cutoff are recorded in the JSON file.

The regression test loads each artifact through the production loader and checks
exact prediction equality. It exercises old module paths for Config, both model
classes, CPUCountRegressor and FeatureEngineer without retaining the old packages.
Regenerate only deliberately using the stated historical revision. Generating new
fixtures from the current modules would no longer test migration compatibility.
