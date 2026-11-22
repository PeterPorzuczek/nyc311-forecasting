# Acceptance checks

| Area | Tests |
|---|---|
| Pagination, day boundaries, key types, retry/429/5xx | test_api.py |
| A→B→A history, field replacement, quarantine, stale observations | test_storage.py |
| Journal and partial bulk writes, crashes at every boundary, fencing | test_storage.py, test_runtime_contracts.py |
| Snapshots, count reconciliation, missing values vs zeros, day corrections, DST, maturity | test_data_time.py |
| Feature causality, cutoff windows, holidays | test_data_time.py, test_models.py |
| CatBoost Poisson: mean/log link, categories, zeros, serialization, determinism | test_models.py |
| Integer forecasts, half-up rounding, invalid values, consistent metrics | test_models.py, test_pipeline.py |
| Chronological selection, holdout, baseline threshold, short history | test_models.py, test_reuse_failures.py |
| Retries, separate runs, artifact hashes, publication after midnight | test_reuse_failures.py |
| Versioned labels and unavailable future labels | test_evaluation.py |
| CLI, manifests, incomplete ingestion blocking later stages | test_pipeline.py, test_runtime_contracts.py |
| Native HTTP fixture → Mongo → 3 candidates → integer forecasts | test_pipeline.py |
| Application database protection, isolated mongod and workspace | test_pipeline.py, test_restart.py |

Exact execution results are in [verification.md](verification.md) and the JUnit report.
These tests do not establish CatBoost's superiority on real data; that comparison is
reported separately in [real_run.md](real_run.md).
