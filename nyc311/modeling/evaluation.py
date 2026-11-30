from nyc311.modeling.diagnostics import metrics
from nyc311.core.common import ConfigError, digest, utcnow
from nyc311.core.category_labels import combine_label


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
    dataset_categories = dataset.get("category_keys") or db.daily_counts.distinct(
        "complaint_type_group", {"dataset_id": dataset["dataset_id"]})
    evaluated, skipped, provisional = 0, 0, 0
    actual, predicted = [], []
    with handler.lease("evaluation") as lease:
        for run in runs:
            forecasts = list(db.forecasts.find({"forecast_run_id": run["run_id"]}))
            forecast_categories = run.get("category_keys") or sorted({f["complaint_type_group"] for f in forecasts})
            labels = list(db.daily_counts.find({"dataset_id": dataset["dataset_id"],
                                               "date": {"$in": sorted({f["target_date"] for f in forecasts})}}))
            for forecast in forecasts:
                label = combine_label([r for r in labels if r["borough"] == forecast["borough"] and r["date"] == forecast["target_date"]],
                                      forecast["complaint_type_group"], forecast_categories, dataset_categories)
                if not label:
                    skipped += 1
                    continue
                admitted = label["coverage_status"] == "mature" and label["request_count"] is not None
                observed = label["request_count"] if admitted else label.get("observed_count") if label.get("ingestion_complete") else None
                status = "admitted" if admitted else "provisional" if observed is not None else "unavailable"
                version = digest([dataset["dataset_id"], observed, status])
                key = digest([forecast["_id"], version])
                if not db.forecast_evaluations.find_one({"_id": key}):
                    lease.commit("forecast_evaluations", key, {"forecast_id": forecast["_id"], "forecast_run_id": run["run_id"],
                                  "label_version": version, "dataset_id": dataset["dataset_id"], "evaluated_at": utcnow(),
                                  "label_as_of_at": dataset["as_of_at"],
                                  "y_true": label["request_count"] if admitted else None, "y_pred": forecast["y_pred"],
                                  "observed_count": observed, "label_status": status,
                                  "label_quality": label.get("label_quality"), "source_observed_at": label.get("source_observed_at"),
                                  "metrics": metrics([label["request_count"]], [forecast["y_pred"]]) if admitted else metrics([], [])})
                if not admitted:
                    skipped += 1
                    provisional += int(status == "provisional")
                    continue
                evaluated += 1
                actual.append(label["request_count"])
                predicted.append(forecast["y_pred"])
    return {"evaluated": evaluated, "provisional": provisional, "skipped_no_mature_label": skipped, "metrics": metrics(actual, predicted),
            "label_dataset_id": dataset["dataset_id"]}
