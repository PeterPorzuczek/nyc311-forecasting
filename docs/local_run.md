# Local six-month run

Configuration: `config/local_six_months.json`. The range May 21–November 20, 2026
covers six calendar months (184 days), ending two days before the forecast origin.
MongoDB: `localhost:27017/nyc311_forecasting`. The database was cleared at the user's
explicit request before this historical import; ordinary script execution does not clear it.

```sh
python scripts/run_local.py --run-id nyc311-catboost-6m-20261122 --start-date 2026-05-21 --end-date 2026-11-20
python scripts/run_local.py --run-id nyc311-catboost-6m-20261122 --start-date 2026-05-21 --end-date 2026-11-20 --resume
```

The script stops when a stage fails. Resuming preserves the checkpoint, time context
and snapshot. New observations require a new run ID. Host setup, individual stage
commands and tests are documented in the [README](../README.md).

The initial import accepts one complete read of a day at least two days old.
The default profile requires another read after 12 hours. Neither policy guarantees
that the provider will not publish later corrections.

Persistent models on the verified host: `C:/Users/pporzuczek/AppData/Local/nyc311/models`.
Persistent reports: `C:/Users/pporzuczek/AppData/Local/nyc311/runs/nyc311-catboost-6m-20261122`.
Results and limitations: [real_run.md](real_run.md).
