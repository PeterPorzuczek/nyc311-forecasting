from datetime import timedelta

import pytest

from nyc311.core.common import utcnow
from nyc311.ingestion.service import Ingestor
from nyc311.ingestion.maturity import assess_maturity, extend_profile
from tests.fixtures import FixtureAPI
from tests.test_api import row
from nyc311.preparation.dataset_builder import DatasetBuilder


def profile(count, hours=24):
    return {"count": count, "hours": {str(h): 1 for h in range(hours)}}


def test_age_and_complete_http_read_do_not_certify_partial_day(config):
    quality = assess_maturity(config, 2, 2, profile(4022, 16), profile(4022, 16))
    assert quality["status"] == "provisional"
    assert quality["reasons"] == ["source_day_has_missing_hours"]


def test_large_revisions_wait_for_stability_and_separated_reads(config):
    config.maturity_min_reads = 2
    quality = assess_maturity(config, 2, 1, profile(9968), profile(4022))
    assert set(quality["reasons"]) == {"awaiting_separated_reread", "daily_count_still_changing"}
    assert assess_maturity(config, 3, 2, profile(9968), profile(9968))["status"] == "admitted"
    assert assess_maturity(config, 3, 2, profile(11000), profile(9968))["status"] == "provisional"


def test_sparse_empty_and_dst_days_are_not_falsely_rejected(config):
    assert assess_maturity(config, 3, 2, profile(0, 0), profile(0, 0))["status"] == "admitted"
    assert assess_maturity(config, 3, 2, profile(1, 1), profile(2, 1))["status"] == "admitted"
    spring = profile(10000)
    del spring["hours"]["2"]
    assert assess_maturity(config, 3, 2, spring, spring)["status"] == "admitted"


def test_profile_accumulates_pages_using_local_hours(config):
    first = extend_profile(None, [row(created="2026-11-01T05:30:00Z")], config.business_timezone)
    second = extend_profile(first, [row(created="2026-11-01T06:30:00Z")], config.business_timezone)
    assert first == {"count": 1, "hours": {"1": 1}}
    assert second == {"count": 2, "hours": {"1": 2}}


@pytest.mark.integration
def test_truncated_day_is_observed_but_not_a_training_label(mongo, config):
    config.page_size = 50
    config.maturity_hour_check_min_count = 10
    seed = [row(f"old-{h}", f"2026-11-01T{h:02}:00:00") for h in range(24)]
    partial = [row(f"new-{h}", f"2026-11-02T{h:02}:00:00") for h in range(16)]
    api = FixtureAPI(seed + partial, config.page_size)
    ingestion = Ingestor(mongo, config, api).run("partial-day", "a", "backfill", "2026-11-01", "2026-11-02", purpose="backtest")
    coverage = mongo.db.dataset_coverage.find_one({"date": "2026-11-02"})
    assert coverage["ingestion_complete"] is True
    assert coverage["data_maturity_status"] == "immature"
    assert coverage["source_profile"]["count"] == 16
    dataset = DatasetBuilder(mongo, config).build(ingestion, "a")
    assert dataset["data_through_date"] == "2026-11-01"
    labels = list(mongo.db.daily_counts.find({"dataset_id": dataset["dataset_id"], "date": "2026-11-02"}))
    assert all(label["request_count"] is None for label in labels)
    assert sum(label["observed_count"] for label in labels) == 16
    api.rows = seed + [row(f"new-{h}", f"2026-11-02T{h:02}:00:00") for h in range(24)]
    Ingestor(mongo, config, api).run("revision", "b", "backfill", "2026-11-02", "2026-11-02", purpose="backtest")
    assert mongo.db.dataset_coverage.find_one({"date": "2026-11-02"})["data_maturity_status"] == "immature"
    Ingestor(mongo, config, api).run("stable", "c", "backfill", "2026-11-02", "2026-11-02", purpose="backtest")
    assert mongo.db.dataset_coverage.find_one({"date": "2026-11-02"})["data_maturity_status"] == "mature"
    assert sum(r["observed_count"] for r in mongo.db.daily_counts.find({"dataset_id": dataset["dataset_id"], "date": "2026-11-02"})) == 16


@pytest.mark.integration
def test_rapid_retry_cannot_advance_stability_reference(mongo, config, monkeypatch):
    config.page_size = 50
    config.maturity_min_reads = 2
    config.maturity_read_separation_hours = 12
    config.maturity_hour_check_min_count = 10
    now = utcnow()
    monkeypatch.setattr("nyc311.ingestion.service.utcnow", lambda: now)
    api = FixtureAPI([row(str(h), f"2026-11-02T{h:02}:00:00") for h in range(16)], config.page_size)
    def reread(run_id):
        Ingestor(mongo, config, api).run(run_id, run_id, "backfill", "2026-11-02", "2026-11-02", purpose="backtest")
        return mongo.db.dataset_coverage.find_one({"date": "2026-11-02"})
    reread("first")
    api.rows = [row(str(h), f"2026-11-02T{h:02}:00:00") for h in range(24)]
    retry = reread("rapid")
    assert retry["qualified_reads"] == 1
    assert retry["qualified_profile"]["count"] == 16
    assert retry["data_maturity_status"] == "immature"
    now += timedelta(hours=13)
    changed = reread("separated-change")
    assert changed["qualified_reads"] == 2
    assert changed["qualified_profile"]["count"] == 24
    assert changed["label_quality"]["reasons"] == ["daily_count_still_changing"]
    rapid = reread("rapid-after-change")
    assert rapid["qualified_reads"] == 2
    assert rapid["data_maturity_status"] == "immature"
    assert rapid["label_quality"]["reasons"] == ["awaiting_separated_reread"]
    now += timedelta(hours=13)
    assert reread("separated-stable")["data_maturity_status"] == "mature"
    assert reread("rapid-after-admission")["data_maturity_status"] == "mature"
