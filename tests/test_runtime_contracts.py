import ast

import pytest

from pipeline.common import ROOT, ConfigError
from pipeline.ingestion import Ingestor
from tests.fixtures import FixtureAPI
from tests.test_api import row


def test_runtime_contracts():
    forbidden = ("selenium", "webdriver", "LoadCorrectorML", "MASTER_DATASET.csv")
    active = [p for p in ROOT.rglob("*.py") if not any(x in p.parts for x in (".venv", "tests"))]
    for file in active:
        source = file.read_text(encoding="utf-8")
        ast.parse(source)
        assert not any(word in source for word in forbidden), file
    assert not (ROOT / "MASTER_DATASET.csv").exists()
    for file in (ROOT / "jenkins").glob("Jenkinsfile.*"):
        source = file.read_text(encoding="utf-8")
        assert "agent { label 'python-mongo' }" in source
        assert "disableConcurrentBuilds()" in source
        assert "abortPrevious" not in source
        assert "withCredentials" in source
        assert "junit" in source and "archiveArtifacts" in source
        assert "sudo" not in source


@pytest.mark.integration
def test_write_before_checkpoint_recovery(mongo, config, monkeypatch):
    api = FixtureAPI([row()], config.page_size)
    from load.mongo_client import MongoLease
    original = MongoLease.commit
    failed = False

    def intercept(self, collection, key, document, **kwargs):
        nonlocal failed
        if collection == "checkpoints" and not failed:
            failed = True
            raise RuntimeError("crash before checkpoint")
        return original(self, collection, key, document, **kwargs)

    monkeypatch.setattr(MongoLease, "commit", intercept)
    with pytest.raises(RuntimeError, match="checkpoint"):
        Ingestor(mongo, config, api).run("crash", "a", "backfill", "2026-11-01", "2026-11-01", purpose="backtest")
    assert mongo.db.raw_current.count_documents({}) == 1
    result = Ingestor(mongo, config, api).run("crash", "b", "backfill", resume=True, purpose="backtest")
    assert result["status"] == "completed"
    assert result["counters"]["inserted"] == 1
    assert mongo.db.raw_history.count_documents({}) == 1


@pytest.mark.integration
def test_checkpoint_before_coverage_recovery(mongo, config, monkeypatch):
    api = FixtureAPI([], config.page_size)
    from load.mongo_client import MongoLease
    original = MongoLease.commit
    failed = False

    def intercept(self, collection, key, document, **kwargs):
        nonlocal failed
        if collection == "dataset_coverage" and document.get("ingestion_complete") and not failed:
            failed = True
            raise RuntimeError("crash before coverage")
        return original(self, collection, key, document, **kwargs)

    monkeypatch.setattr(MongoLease, "commit", intercept)
    with pytest.raises(RuntimeError, match="coverage"):
        Ingestor(mongo, config, api).run("coverage", "a", "backfill", "2026-11-01", "2026-11-01", purpose="backtest")
    result = Ingestor(mongo, config, api).run("coverage", "b", "backfill", resume=True, purpose="backtest")
    assert result["status"] == "completed"
    assert mongo.db.dataset_coverage.find_one({"_id": "2026-11-01"})["ingestion_complete"]


@pytest.mark.integration
def test_presentation_completed_only(mongo):
    from presentation.app import get_results
    for i in range(4):
        mongo.db.prediction_results.insert_one({"_id": str(i), "run_id": str(i), "status": "running" if i == 0 else "completed", "issued_at": str(i)})
    assert len(get_results(mongo.db, limit=2)) == 2
    assert not get_results(mongo.db, run_id="0")
    assert get_results(mongo.db, run_id="1")[0]["forecasts"] == []


@pytest.mark.integration
def test_incomplete_ingestion_cannot_feed_transform(mongo, config):
    from pipeline.manifests import input_manifest
    mongo.db.manifests.insert_one({"_id": "partial:ingestion", "stage": "ingestion", "status": "partial"})
    with pytest.raises(ConfigError, match="incomplete"):
        input_manifest(mongo, "partial:ingestion", "ingestion", "partial", config.hash)


@pytest.mark.integration
def test_dataset_bulk_recovers_after_partial_feature_publication(mongo, config, monkeypatch):
    from load.mongo_client import MongoLease
    from transform.dataset_builder import DatasetBuilder
    config.write_batch_size = 3
    ingestion = Ingestor(mongo, config, FixtureAPI([], config.page_size)).run(
        "dataset-batch", "one", "backfill", "2026-11-01", "2026-11-03", purpose="backtest")
    original = MongoLease.commit_batch
    failed = False

    def fail_once(self, mutations, fail_at=None):
        nonlocal failed
        if mutations[0]["collection"] == "features" and not failed:
            failed = True
            return original(self, mutations, fail_at="current")
        return original(self, mutations, fail_at)

    monkeypatch.setattr(MongoLease, "commit_batch", fail_once)
    with pytest.raises(RuntimeError, match="Injected"):
        DatasetBuilder(mongo, config).build(ingestion, "one")
    assert mongo.db.features.count_documents({}) == 3
    manifest = DatasetBuilder(mongo, config).build(ingestion, "two", resume=True)
    assert manifest["status"] == "completed"
    assert mongo.db.features.count_documents({}) == 6
    assert mongo.db.daily_counts.count_documents({}) == 6
    assert DatasetBuilder(mongo, config).load_panel(manifest["dataset_id"]).request_count.sum() == 0
