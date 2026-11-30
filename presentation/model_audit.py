"""A bounded public view of selection evidence already persisted by the pipeline."""
import math


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0 else None


def identifier(value):
    return value if isinstance(value, str) and 0 < len(value) <= 200 else None


def period(folds):
    if not isinstance(folds, list):
        return None
    dates = sorted({value for fold in folds if isinstance(fold, list)
                    for value in fold if isinstance(value, str) and len(value) == 10})
    if not dates:
        return None
    return {"fold_count": len(folds), "days": len(dates), "from": dates[0], "through": dates[-1]}


def evaluation(report, dates):
    if not isinstance(report, dict):
        return None
    return {"status": identifier(report.get("status")), "mae": number((report.get("metrics") or {}).get("mae")),
            "days": len(dates) if dates else number(report.get("days"))}


def get_model_audit(db, run):
    model_id, source = identifier(run.get("model_id")), identifier(run.get("selection_run_id"))
    fields = ("selection_run_id", "selection_date", "trained_at", "trained_from", "trained_through", "training_rows",
              "validation_mode", "prediction_statistic", "scope", "refit_days", "folds", "holdout_dates",
              "holdout_result.status", "holdout_result.metrics.mae", "holdout_result.days",
              "baseline_holdout_result.status", "baseline_holdout_result.metrics.mae", "baseline_holdout_result.days")
    metadata = db.models.find_one({"_id": model_id, "status": "completed"}, {key: 1 for key in fields}) if model_id else None
    metadata_status = "available" if metadata else "not_recorded"
    model_source = identifier(metadata.get("selection_run_id")) if metadata else None
    if metadata and source and model_source and source != model_source:
        metadata, metadata_status = None, "inconsistent"
    elif metadata and not model_source:
        metadata_status = "partial"
    if not source and metadata:
        source = identifier(metadata.get("selection_run_id"))
    candidates = []
    if source:
        projection = {"_id": 0, "candidate": 1, "status": 1, "metrics.mae": 1, "days": 1, "duration_seconds": 1}
        for report in db.model_runs.find({"run_id": source}, projection).sort("candidate", 1).limit(8):
            candidates.append({"candidate": identifier(report.get("candidate")), "status": identifier(report.get("status")),
                               "mae": number((report.get("metrics") or {}).get("mae")), "days": number(report.get("days")),
                               "duration_seconds": number(report.get("duration_seconds"))})
    public_model = None
    if metadata:
        public_model = {key: metadata[key] for key in fields[:10] if key in metadata}
    return {"selection_run_id": source, "reused": source != run.get("run_id") if source and run.get("run_id") else None,
            "metadata_status": metadata_status, "model": public_model, "candidates": candidates,
            "validation": period(metadata.get("folds")) if metadata else None,
            "holdout": evaluation(metadata.get("holdout_result"), metadata.get("holdout_dates")) if metadata else None,
            "baseline_holdout": evaluation(metadata.get("baseline_holdout_result"), metadata.get("holdout_dates")) if metadata else None}
