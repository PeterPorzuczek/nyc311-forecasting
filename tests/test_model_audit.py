import json

import pytest

from nyc311.frontend.app import get_results
from nyc311.frontend.model_audit import period


def seed(mongo):
    mongo.db.prediction_results.insert_one({"_id": "forecast-new", "run_id": "forecast-new", "status": "completed",
        "model_id": "model-original", "selection_run_id": "selection-old", "selected_model": "weekday_mean4",
        "selection": {"selected_model": "weekday_mean4"}})
    mongo.db.models.insert_one({"_id": "model-original", "status": "completed", "selection_run_id": "selection-old",
        "selection_date": "2026-11-26T12:00:00Z", "trained_from": "2026-05-25", "trained_through": "2026-11-23",
        "training_rows": 3600, "folds": [["2026-11-01", "2026-11-02"], ["2026-11-03", "2026-11-04"]],
        "holdout_dates": ["2026-11-05", "2026-11-06"], "validation_mode": "retrospective_reconstructed",
        "holdout_result": {"status": "ok", "metrics": {"mae": 7.5}, "records": [{"secret": "NOT_PUBLIC"}]},
        "artifact": {"path": "NOT_PUBLIC", "library_versions": {"catboost": "1.2.10"}},
        "feature_importance": {"NOT_PUBLIC": 99}})
    mongo.db.models.insert_one({"_id": "newest-unrelated", "status": "completed", "selection_run_id": "wrong-source"})
    mongo.db.model_runs.insert_many([
        {"run_id": "selection-old", "candidate": "weekday_mean4", "status": "ok", "metrics": {"mae": 8.0},
         "days": 4, "duration_seconds": 1.5, "artifact": "NOT_PUBLIC", "records": [{"secret": "NOT_PUBLIC"}]},
        {"run_id": "selection-old", "candidate": "catboost_mae", "status": "failed", "error": "NOT_PUBLIC"},
        {"run_id": "forecast-new", "candidate": "catboost_mae", "status": "ok", "metrics": {"mae": 0.1}},
    ])


@pytest.mark.integration
def test_audit_follows_original_model_and_selection_without_exposing_raw_logs(mongo):
    seed(mongo)
    result = get_results(mongo.db, "forecast-new")[0]
    audit = result["model_audit"]
    assert audit["selection_run_id"] == "selection-old" and audit["reused"] is True
    assert audit["model"]["trained_through"] == "2026-11-23"
    assert audit["validation"] == {"fold_count": 2, "days": 4, "from": "2026-11-01", "through": "2026-11-04"}
    assert audit["holdout"]["mae"] == 7.5 and audit["holdout"]["days"] == 2
    candidates = {row["candidate"]: row for row in audit["candidates"]}
    assert candidates["weekday_mean4"]["mae"] == 8.0
    assert candidates["catboost_mae"]["status"] == "failed"
    assert candidates["catboost_mae"]["mae"] is None
    assert "NOT_PUBLIC" not in json.dumps(audit)
    assert mongo.db.prediction_results.find_one({"_id": "forecast-new"}).get("model_audit") is None


@pytest.mark.integration
def test_missing_metadata_keeps_saved_candidates_and_unknown_training_dates(mongo):
    seed(mongo)
    mongo.db.models.delete_one({"_id": "model-original"})
    audit = get_results(mongo.db, "forecast-new")[0]["model_audit"]
    assert audit["model"] is None and audit["reused"] is True
    assert len(audit["candidates"]) == 2
    assert audit["validation"] is None and audit["holdout"] is None


@pytest.mark.integration
def test_old_publication_does_not_invent_selection_or_zero_scores(mongo):
    mongo.db.prediction_results.insert_one({"_id": "legacy", "run_id": "legacy", "status": "completed"})
    audit = get_results(mongo.db, "legacy")[0]["model_audit"]
    assert audit["selection_run_id"] is None and audit["reused"] is None
    assert audit["candidates"] == [] and audit["model"] is None


@pytest.mark.integration
def test_conflicting_model_provenance_is_not_attached_to_a_forecast(mongo):
    seed(mongo)
    mongo.db.models.update_one({"_id": "model-original"}, {"$set": {"selection_run_id": "wrong-source"}})
    audit = get_results(mongo.db, "forecast-new")[0]["model_audit"]
    assert audit["model"] is None
    assert audit["metadata_status"] == "inconsistent"
    assert {row["candidate"] for row in audit["candidates"]} == {"weekday_mean4", "catboost_mae"}


@pytest.mark.integration
def test_missing_model_selection_reference_preserves_exact_model_facts(mongo):
    seed(mongo)
    mongo.db.models.update_one({"_id": "model-original"}, {"$unset": {"selection_run_id": ""}})
    audit = get_results(mongo.db, "forecast-new")[0]["model_audit"]
    assert audit["metadata_status"] == "partial"
    assert audit["model"]["trained_through"] == "2026-11-23"
    assert audit["selection_run_id"] == "selection-old" and len(audit["candidates"]) == 2


def test_validation_summary_does_not_silently_truncate_saved_folds():
    from datetime import date, timedelta
    dates = [(date(2025, 1, 1) + timedelta(days=i)).isoformat() for i in range(400)]
    assert period([dates]) == {"fold_count": 1, "days": 400, "from": dates[0], "through": dates[-1]}
    assert period([[d] for d in dates])["days"] == 400


@pytest.mark.integration
def test_audit_exposes_saved_relative_method_and_filters_unknown_transform(mongo):
    seed(mongo)
    mongo.db.models.update_one({'_id': 'model-original'}, {'$set': {'target_transform': 'weekday_relative_residual'}})
    mongo.db.model_runs.update_one({'run_id': 'selection-old', 'candidate': 'catboost_mae'},
                                   {'$set': {'target_transform': 'weekday_relative_residual'}})
    audit = get_results(mongo.db, 'forecast-new')[0]['model_audit']
    assert audit['model'].get('target_transform') == 'weekday_relative_residual'
    candidate = next(row for row in audit['candidates'] if row['candidate'] == 'catboost_mae')
    assert candidate.get('target_transform') == 'weekday_relative_residual'
    mongo.db.models.update_one({'_id': 'model-original'}, {'$set': {'target_transform': 'NOT_PUBLIC'}})
    mongo.db.model_runs.update_one({'run_id': 'selection-old', 'candidate': 'catboost_mae'},
                                   {'$set': {'target_transform': 'NOT_PUBLIC'}})
    assert 'NOT_PUBLIC' not in json.dumps(get_results(mongo.db, 'forecast-new')[0]['model_audit'])
