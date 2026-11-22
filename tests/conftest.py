import os
import re
from uuid import uuid4

import pytest
from pymongo.errors import PyMongoError

from load.mongo_client import MongoDBHandler
from pipeline.common import Config


def safe_test_database(name):
    if not re.fullmatch(r"nyc311_test_[A-Za-z0-9_]{8,80}", name or ""):
        raise ValueError("Test database must use reserved nyc311_test_ prefix and unique suffix >= 8 chars")
    if name == os.getenv("MONGO_DB_NAME", "nyc311_forecasting"):
        raise ValueError("Refusing application database")
    return name


@pytest.fixture
def config():
    return Config(boroughs=["QUEENS"], categories=["Noise - Residential"], unknown_policy="exclude",
                  page_size=2, maturity_days=2, maturity_min_reads=1, maturity_read_separation_hours=0,
                  min_train_days=14, folds=2, fold_days=2, holdout_days=3, min_feature_history_days=7,
                  catboost_iterations=30, catboost_depth=3, update_mode="disabled", max_training_days=365,
                  candidate_timeout_seconds=60)


@pytest.fixture
def mongo(config, tmp_path, monkeypatch):
    uri, base = os.getenv("MONGO_TEST_URI"), os.getenv("MONGO_TEST_DB_NAME")
    required = os.getenv("REQUIRE_MONGO_TESTS") == "1"
    if not uri or not base:
        if required:
            pytest.fail("CI requires MONGO_TEST_URI and unique MONGO_TEST_DB_NAME")
        pytest.skip("Native Mongo tests require explicit MONGO_TEST_URI/MONGO_TEST_DB_NAME")
    safe_test_database(base)
    own_name = safe_test_database(base + "_" + uuid4().hex[:10])
    try:
        handler = MongoDBHandler(config, uri=uri, db_name=own_name)
    except PyMongoError:
        if required:
            pytest.fail("Required native Mongo unavailable")
        pytest.skip("Native Mongo unavailable")
    monkeypatch.setenv("MODEL_ARTIFACT_DIR", str(tmp_path / "persistent_models"))
    monkeypatch.setenv("RUN_ARTIFACT_DIR", str(tmp_path / "persistent_runs"))
    handler.ensure_indexes()
    try:
        yield handler
    finally:
        # Only this fixture's random database. Never enumerate/drop application DBs.
        assert handler.db.name == own_name
        safe_test_database(own_name)
        handler.client.drop_database(own_name)
        handler.close()
