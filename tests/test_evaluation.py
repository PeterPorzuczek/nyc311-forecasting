from datetime import timedelta

import pytest

from pipeline.common import digest, utcnow
from pipeline.evaluation import evaluate


@pytest.mark.integration
def test_revised_label_creates_evaluation_not_forecast_mutation(mongo):
    db = mongo.db
    forecast = {"_id": "forecast", "forecast_run_id": "run", "target_date": "2026-11-01", "borough": "QUEENS",
                "complaint_type_group": "OTHER", "y_pred": 4.5}
    db.prediction_results.insert_one({"_id": "run", "run_id": "run", "status": "completed", "issued_at": utcnow()})
    db.forecasts.insert_one(forecast.copy())
    for i, label in enumerate([4, 6]):
        dataset_id = f"labels-{i}"
        db.dataset_manifests.insert_one({"_id": dataset_id, "dataset_id": dataset_id, "status": "completed",
                                        "as_of_at": utcnow() + timedelta(seconds=i)})
        db.daily_counts.insert_one({"_id": digest([dataset_id]), "dataset_id": dataset_id, "date": forecast["target_date"],
                                    "borough": "QUEENS", "complaint_type_group": "OTHER", "request_count": label, "coverage_status": "mature"})
        assert evaluate(mongo, "run", dataset_id)["evaluated"] == 1
        assert evaluate(mongo, "run", dataset_id)["evaluated"] == 1
    assert db.forecast_evaluations.count_documents({}) == 2
    assert db.forecasts.find_one({"_id": "forecast"}) == forecast
