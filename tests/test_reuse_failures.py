from pathlib import Path

import pytest

from nyc311.ingestion.nyc311_scraper import APIError
from nyc311.core.common import ModelingError, dates
from nyc311.ingestion.service import Ingestor
from nyc311.modeling.prediction import Predictor, load_model
from tests.fixtures import FixtureAPI
from tests.test_api import row
from nyc311.preparation.dataset_builder import DatasetBuilder

pytestmark = pytest.mark.integration


def test_reuse_preserves_selection_lineage_and_new_run_history(mongo, config):
    api = FixtureAPI([row(d, d + "T12:00:00") for d in dates("2026-11-01", "2026-11-11")], config.page_size)
    datasets = []
    for run, end, origin in [("first", "2026-11-10", "2026-11-12"), ("next", "2026-11-11", "2026-11-13")]:
        ingestion = Ingestor(mongo, config, api).run(run, run, "backfill", "2026-11-01", end, origin=origin, purpose="backtest")
        datasets.append(DatasetBuilder(mongo, config).build(ingestion, run))
    first = Predictor(mongo, config).run(datasets[0], "first", policy="train")
    second = Predictor(mongo, config).run(datasets[1], "next", policy="reuse", model_id=first["model_id"])
    assert first["model_id"] == second["model_id"]
    assert second["selection_run_id"] == "first"
    assert mongo.db.models.count_documents({}) == 1
    assert mongo.db.forecasts.count_documents({}) == 2 * len(config.groups)
    model = mongo.db.models.find_one({"_id": first["model_id"]})
    path = Path(model["artifact"]["path"])
    path.write_bytes(path.read_bytes() + b"corrupted")
    with pytest.raises(ModelingError, match="checksum"):
        load_model(model, config)


def test_reporting_failure_preserves_primary_exception(mongo, config, monkeypatch):
    api = FixtureAPI([], config.page_size)
    api.failure = APIError("original API failure")
    ingestor = Ingestor(mongo, config, api)

    def broken_report(*args):
        raise RuntimeError("secondary diagnostics unavailable")

    monkeypatch.setattr(ingestor, "summary", broken_report)
    with pytest.raises(APIError, match="original API"):
        ingestor.run("failed", "a", "backfill", "2026-11-01", "2026-11-01", purpose="backtest")


def test_server_clock_blocks_late_atomic_publication(mongo):
    from datetime import timedelta
    from nyc311.core.common import utcnow
    with mongo.lease("prediction:test") as lease:
        lease.commit("prediction_results", "test", {"status": "running"})
        with pytest.raises(ModelingError, match="server rejected"):
            lease.commit("prediction_results", "test", {"status": "completed", "publication_deadline": utcnow() - timedelta(seconds=1)})
        assert mongo.db.prediction_results.find_one({"_id": "test"})["status"] == "running"
        assert mongo.db.pipeline_locks.find_one({"_id": "prediction:test"})["pending"] is None
        lease.commit("prediction_results", "test", {"status": "completed", "publication_deadline": utcnow() + timedelta(hours=1)})
        assert mongo.db.prediction_results.find_one({"_id": "test"})["status"] == "completed"


def test_snapshot_committed_report_retry_never_refetches(mongo, config):
    api = FixtureAPI([row()], config.page_size)
    original = Ingestor(mongo, config, api).run("snapshot", "a", "backfill", "2026-11-01", "2026-11-01", purpose="backtest")
    mongo.db.manifests.delete_one({"_id": "snapshot:ingestion"})
    api.failure = APIError("HTTP must not be called after frozen snapshot")
    resumed = Ingestor(mongo, config, api).run("snapshot", "b", "backfill", resume=True, purpose="backtest")
    assert resumed["snapshot_id"] == original["snapshot_id"]
    assert resumed["as_of_at"] == original["as_of_at"]
    assert api.failure is not None


def test_update_checkpoint_repairs_watermark_after_crash(mongo, config, monkeypatch):
    from datetime import timedelta
    from nyc311.core.common import utcnow
    from nyc311.storage.mongo_client import MongoLease
    config.update_mode = "enabled"
    api = FixtureAPI([{**row(), ":updated_at": (utcnow() - timedelta(seconds=1)).isoformat()}], config.page_size, updates=True)
    Ingestor(mongo, config, api).run("seed", "seed", "backfill", "2026-11-01", "2026-11-01", purpose="backtest")
    original = MongoLease.commit
    failed = False

    def intercept(self, collection, key, document, **kwargs):
        nonlocal failed
        if collection == "ingestion_state" and key == "updated" and not failed:
            failed = True
            raise RuntimeError("after checkpoint before watermark")
        return original(self, collection, key, document, **kwargs)

    monkeypatch.setattr(MongoLease, "commit", intercept)
    with pytest.raises(RuntimeError, match="watermark"):
        Ingestor(mongo, config, api).run("update", "a", "daily", end="2026-11-01", purpose="backtest")
    assert mongo.db.checkpoints.find_one({"_id": "update:updated"})["state"] == "completed"
    Ingestor(mongo, config, api).run("update", "b", "daily", resume=True, purpose="backtest")
    assert mongo.db.ingestion_state.find_one({"_id": "updated"})["complete"]
