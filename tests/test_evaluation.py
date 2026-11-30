from datetime import timedelta

import pytest

from nyc311.core.common import digest, utcnow
from nyc311.modeling.evaluation import evaluate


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


@pytest.mark.integration
def test_provisional_revision_replaces_display_without_scoring_or_changing_forecast(mongo):
    from nyc311.frontend.app import get_results
    db = mongo.db
    forecast = {"_id": "forecast", "forecast_run_id": "run", "target_date": "2026-11-23", "borough": "QUEENS",
                "complaint_type_group": "OTHER", "y_pred": 12654}
    db.prediction_results.insert_one({"_id": "run", "run_id": "run", "status": "completed", "issued_at": utcnow()})
    db.forecasts.insert_one(forecast.copy())
    for i, (count, admitted) in enumerate([(4022, True), (9968, False), (10000, True)]):
        dataset = f"labels-{i}"
        db.dataset_manifests.insert_one({"_id": dataset, "dataset_id": dataset, "status": "completed", "as_of_at": utcnow()})
        db.daily_counts.insert_one({"dataset_id": dataset, "date": "2026-11-23", "borough": "QUEENS", "complaint_type_group": "OTHER",
            "request_count": count if admitted else None, "observed_count": count, "ingestion_complete": True,
            "coverage_status": "mature" if admitted else "missing_or_immature"})
        result = evaluate(mongo, "run", dataset)
        assert result["evaluated"] == int(admitted)
        assert result["provisional"] == int(not admitted)
        assert result["metrics"]["n"] == int(admitted)
        displayed = get_results(db, run_id="run")[0]
        assert displayed["actual_status"] == ("admitted" if admitted else "provisional")
        assert displayed["observed_total"] == count
        assert displayed["actual_metrics"]["n"] == int(admitted)
        assert displayed["forecasts"][0]["y_true"] == (count if admitted else None)
        evaluate(mongo, "run", dataset)
    assert db.forecast_evaluations.count_documents({}) == 3
    assert db.forecasts.find_one({"_id": "forecast"}) == forecast
    old = "late-evaluation-of-old-source"
    db.dataset_manifests.insert_one({"_id": old, "dataset_id": old, "status": "completed", "as_of_at": utcnow() - timedelta(days=1)})
    db.daily_counts.insert_one({"dataset_id": old, "date": "2026-11-23", "borough": "QUEENS", "complaint_type_group": "OTHER",
        "request_count": 1, "coverage_status": "mature"})
    evaluate(mongo, "run", old)
    assert get_results(db, run_id="run")[0]["observed_total"] == 10000
