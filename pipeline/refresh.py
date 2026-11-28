from datetime import timedelta
from zoneinfo import ZoneInfo

from pipeline.common import ConfigError, QualityError, dates, day, digest, ensure_future, utcnow
from pipeline.manifests import init_run, save_manifest, stage_manifest


def current_snapshot(store, cfg, now=None):





    today = (now or utcnow()).astimezone(ZoneInfo(cfg.business_timezone)).date()
    end = (today - timedelta(days=max(cfg.maturity_days, cfg.source_completed_lag_days))).isoformat()
    state = store.db.ingestion_state.find_one({"_id": "created", "source": cfg.source})
    if not state or state["through_date"] < end:
        return None
    for snap in store.db.snapshots.find({"status": "completed", "end_date": end,
            "category_mapping_version": cfg.category_mapping_version, "config_hash": cfg.hash}).sort("as_of_at", -1):
        if snap["as_of_at"].astimezone(ZoneInfo(cfg.business_timezone)).date() != today:
            continue
        ingestion = store.db.manifests.find_one({"_id": snap["run_id"] + ":ingestion", "status": "completed"})
        if not ingestion or ingestion["snapshot_id"] != snap["_id"]:
            continue
        frozen = {r["date"]: r for r in store.db.snapshot_coverage.find({"snapshot_id": snap["_id"]})}
        live = {r["date"]: r for r in store.db.dataset_coverage.find({"date": {"$gte": snap["start_date"], "$lte": end}})}
        required = list(dates(snap["start_date"], end))
        if all(d in frozen and d in live and frozen[d].get("ingestion_complete")
               and live[d].get("ingestion_complete") and not live[d].get("pending_run_id")
               and frozen[d].get("version") == live[d].get("version") for d in required):
            mature = [d for d in required if frozen[d].get("data_maturity_status") == "mature"]
            if (mature and mature == list(dates(snap["start_date"], mature[-1]))
                    and (today - day(mature[-1])).days <= cfg.max_staleness_days):
                return {**snap, "data_through_date": mature[-1], "provisional_days": required[len(mature):]}
    return None


def fetch_current(store, cfg, run_id, attempt_id, now=None, force_refresh=False):
    from pipeline.ingestion import Ingestor
    now = now or utcnow()
    with store.lease("ingestion", attempt_id):
        snap = current_snapshot(store, cfg, now)
    if snap and not force_refresh:
        return {"status": "completed", "action": "already_current", "api_requests": 0,
                "fetched": 0, "snapshot_id": snap["_id"], "source_run_id": snap["run_id"],
                "data_through_date": snap["data_through_date"], "provisional_days": snap["provisional_days"]}
    if store.db.manifests.find_one({"_id": run_id + ":ingestion", "status": "completed"}):
        raise ConfigError("A completed ingestion is immutable; use a new run ID with --force-refresh")
    today = now.astimezone(ZoneInfo(cfg.business_timezone)).date()
    end = today - timedelta(days=max(cfg.maturity_days, cfg.source_completed_lag_days))
    result = Ingestor(store, cfg).run(run_id, attempt_id, "daily", end=end.isoformat(),
        origin=today.isoformat(), resume=bool(store.db.pipeline_runs.find_one({"_id": run_id})))
    if not current_snapshot(store, cfg, now):
        raise QualityError("Refresh finished without a current snapshot and a contiguous admitted training window; model is blocked")
    return {"status": "completed", "action": "fetched", "ingestion": result}


def refresh_model(store, cfg, run_id, attempt_id, policy="auto", snapshot_id=None):
    from pipeline.prediction import Predictor
    from pipeline.evaluation import evaluate
    from transform.dataset_builder import DatasetBuilder


    with store.lease("ingestion", attempt_id) as lease:
        snap = current_snapshot(store, cfg)
        if not snap:
            raise QualityError("No current snapshot with a contiguous admitted training window; complete fetch before model refresh")
        if snapshot_id and snap["_id"] != snapshot_id:
            raise QualityError("The upstream fetch snapshot is no longer current; restart the chain from fetch")
        params = {"source_run_id": snap["run_id"], "snapshot_id": snap["_id"], "purpose": "production"}
        context = init_run(store, cfg, run_id, attempt_id, "model_refresh", params,
                           bool(store.db.pipeline_runs.find_one({"_id": run_id})), lease)
        ensure_future(context)
        source = store.db.pipeline_runs.find_one({"_id": snap["run_id"]})
        context = {**context, "snapshot_id": snap["_id"], "as_of_at": snap["as_of_at"],
                   "source_run_id": snap["run_id"], "ingestion_plan": source["ingestion_plan"]}
        lease.commit("pipeline_runs", run_id, context)
        ingestion = stage_manifest(context, attempt_id, "ingestion", "completed", fetch_performed=False,
            input_manifest_ids=[snap["run_id"] + ":ingestion"], source_run_id=snap["run_id"],
            quality_checks={"reused_completed_snapshot": True})
        save_manifest(store, ingestion, lease)
    builder = DatasetBuilder(store, cfg)
    dataset_id = digest([snap["_id"], cfg.hash, cfg.feature_schema_version])
    cached = store.db.dataset_manifests.find_one({"_id": dataset_id, "status": "completed"})
    if cached:

        dataset = stage_manifest(context, attempt_id, "dataset", "completed", dataset_id=dataset_id,
            input_manifest_ids=[ingestion["_id"]], quality_checks=cached["quality_checks"],
            data_through_date=cached["data_through_date"], start_date=cached["start_date"],
            feature_schema_version=cfg.feature_schema_version, reused_dataset=True)
        with store.lease("dataset:" + run_id, attempt_id) as lease:
            save_manifest(store, dataset, lease)
    else:
        dataset = builder.build(ingestion, attempt_id, resume=True)
    result = Predictor(store, cfg).run(dataset, attempt_id, policy=policy, resume=True)
    return {"prediction": result, "evaluation": evaluate(store), "fetch_performed": False}


def verify_forecast(store, cfg, run_id, snapshot_id):
    if not run_id or not snapshot_id:
        raise ConfigError("Verification requires the forecast run and upstream snapshot IDs")
    with store.lease("ingestion"):
        snap = current_snapshot(store, cfg)
        if not snap or snap["_id"] != snapshot_id:
            raise QualityError("Source changed or is incomplete after modeling; restart the chain from fetch")
        context = store.db.pipeline_runs.find_one({"_id": run_id, "config_hash": cfg.hash})
        manifest = store.db.manifests.find_one({"_id": run_id + ":prediction", "status": "completed",
            "config_hash": cfg.hash, "snapshot_id": snapshot_id})
        result = store.db.prediction_results.find_one({"_id": run_id, "status": "completed"})
        if not context or not manifest or not result:
            raise QualityError("Expected forecast publication is not completed for the upstream snapshot")
        ensure_future(context)
        dataset_id = manifest["dataset_id"]
        dataset = store.db.dataset_manifests.find_one({"_id": dataset_id, "status": "completed",
            "snapshot_id": snapshot_id, "config_hash": cfg.hash})
        if not dataset or result["dataset_id"] != dataset_id:
            raise QualityError("Forecast dataset lineage does not match the completed source")
        forecasts = list(store.db.forecasts.find({"forecast_run_id": run_id}))
        diagnostics = list(store.db.diagnostics.find({"run_id": run_id}))
        groups = set(cfg.groups)
        for rows in (forecasts, diagnostics):
            if len(rows) != len(groups) or {(r["borough"], r["complaint_type_group"]) for r in rows} != groups:
                raise QualityError("Incomplete forecast or diagnostic group coverage")
        if any(r["snapshot_id"] != snapshot_id or r["dataset_id"] != dataset_id
               or r["target_date"] != context["target_date"] or type(r["y_pred"]) is not int or r["y_pred"] < 0
               for r in forecasts):
            raise QualityError("Invalid forecast counts or publication lineage")
        total = sum(r["y_pred"] for r in forecasts)
        if total != result["forecast_total"] or total != manifest["forecast_total"]:
            raise QualityError("Forecast total does not match its published rows")
        return {"status": "completed", "forecast_run_id": run_id, "snapshot_id": snapshot_id,
            "dataset_id": dataset_id, "forecast_rows": len(forecasts), "diagnostic_rows": len(diagnostics),
            "forecast_total": total, "data_through_date": snap["data_through_date"],
            "provisional_days": snap["provisional_days"]}
