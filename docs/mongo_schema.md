# MongoDB collections

Every `_id` has a built-in unique index. Full additional index definitions are in
`MongoDBHandler.ensure_indexes()`.

| Collection | Identity / role |
|---|---|
| raw_current | `_id=unique_key`, additional unique(unique_key); full payload/hash, revision, first/last seen/changed, day and groups |
| raw_history | `_id=operation_id`, unique(unique_key,revision); observed business-content changes only |
| quarantine | Rejections with reason, observed_at and ingestion_run_id |
| pipeline_runs | `_id=run_id`; immutable time context, configuration, frozen ingestion plan and snapshot pointer |
| manifests | `_id=run_id:stage`; compact stage contract, lineage, status, counters, quality and artifacts |
| checkpoints | `_id=run:stream:range`; separate time/key cursor, pages, counters and state |
| ingestion_state | Separate created/updated documents; committed range/window and explicit backlog |
| dataset_coverage | `_id=local_date`; complete, observed_at, maturity, qualified_reads, version |
| pipeline_locks | `_id=lock_name`; owner, expires_at, fence, sequence, pending |
| journal | `_id=operation_id`; immutable target write, optional history, status |
| snapshots | `_id=snapshot_id`; completed, as_of_at, range, row count, mapping version |
| snapshot_rows | unique(snapshot_id,unique_key); derived-field copy and history revision reference |
| snapshot_coverage | unique(snapshot_id,date); frozen coverage |
| dataset_manifests | `_id=dataset_id`; completed panel and feature schema/lineage |
| daily_counts | unique(dataset_id,date,borough,complaint_type_group); request_count or null, observed_count and coverage |
| features | Same panel uniqueness constraint; versioned causal features |
| model_runs | `_id=hash(selection_run,candidate)`; metrics, errors, breakdowns and detailed-report reference |
| models | `_id=model_id`; shared model, feature definitions, validation/refit policy, selection, artifact/hash/versions |
| diagnostics | `_id=hash(run,group)`; count diagnostics and descriptive stability, without unbounded logs |
| prediction_results | `_id=forecast_run_id`; publication metadata and selection; completed only after all rows |
| forecasts | unique(forecast_run_id,target_date,borough,complaint_type_group); integer y_pred, technical expected_count, rounding_policy, model/snapshot, horizons, issued/as_of |
| forecast_evaluations | unique(forecast_id,label_version); y_true, y_pred, dataset version, evaluated_at and metrics |
| healthchecks | Short-lived write/index permission probe in the selected database, with its own TTL |

Examples for `mongosh`, using a URI from the environment without exposing credentials in Git:

```javascript
use nyc311_forecasting
const latest = db.prediction_results.find({status: 'completed', purpose: 'production'})
  .sort({issued_at: -1}).limit(1).toArray()[0];
latest && ({run_id: latest.run_id, model: latest.selected_model,
  reason: latest.selection_reason, selection: latest.selection});
latest && db.forecasts.find({forecast_run_id: latest.run_id},
  {_id: 0, target_date: 1, borough: 1, complaint_type_group: 1, y_pred: 1}).toArray();
db.model_runs.find({run_id: latest.selection_run_id},
  {candidate: 1, status: 1, metrics: 1, error: 1});
db.checkpoints.find({run_id: 'daily-example', state: {$ne: 'completed'}});
db.ingestion_state.findOne({_id: 'updated'});
db.dataset_coverage.find({data_maturity_status: {$ne: 'mature'}}).limit(20);
```

One database serves one source namespace. A different source dataset needs its own
database unless an identity migration is implemented. This database is reserved for
the NYC311 project.
