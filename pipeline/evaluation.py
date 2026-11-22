"""Append-only evaluations of immutable forecasts using mature dataset labels."""
from analytics.diagnostics import metrics
from pipeline.common import ConfigError, digest, utcnow


def evaluate(handler, forecast_run_id=None, dataset_id=None, max_runs=100):
    db = handler.db
    dataset = db.dataset_manifests.find_one({"_id": dataset_id, "status": "completed"}) if dataset_id else db.dataset_manifests.find_one(
        {"status": "completed"}, sort=[("as_of_at", -1)])
    if not dataset:
        raise ConfigError("No completed label dataset; build one after ingestion")
    query = {"status": "completed"}
    if forecast_run_id:
        query["_id"] = forecast_run_id
    runs = list(db.prediction_results.find(query).sort("issued_at", -1).limit(max_runs))
    if forecast_run_id and not runs:
        raise ConfigError("Forecast run is not completed")
    evaluated, skipped = 0, 0
    actual, predicted = [], []
    with handler.lease("evaluation") as lease:
        for run in runs:
            for forecast in db.forecasts.find({"forecast_run_id": run["run_id"]}):
                label = db.daily_counts.find_one({"dataset_id": dataset["dataset_id"], "date": forecast["target_date"],
                    "borough": forecast["borough"], "complaint_type_group": forecast["complaint_type_group"], "coverage_status": "mature"})
                if not label or label["request_count"] is None:
                    skipped += 1
                    continue
                # Dataset identity preserves the precise label revision even when
                # a later correction happens to return to a previous count.
                version = digest([dataset["dataset_id"], label["request_count"]])
                key = digest([forecast["_id"], version])
                if not db.forecast_evaluations.find_one({"_id": key}):
                    lease.commit("forecast_evaluations", key, {"forecast_id": forecast["_id"], "forecast_run_id": run["run_id"],
                                  "label_version": version, "dataset_id": dataset["dataset_id"], "evaluated_at": utcnow(),
                                  "y_true": label["request_count"], "y_pred": forecast["y_pred"],
                                  "metrics": metrics([label["request_count"]], [forecast["y_pred"]])})
                evaluated += 1
                actual.append(label["request_count"])
                predicted.append(forecast["y_pred"])
    return {"evaluated": evaluated, "skipped_no_mature_label": skipped, "metrics": metrics(actual, predicted),
            "label_dataset_id": dataset["dataset_id"]}
