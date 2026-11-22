
import pandas as pd
import pytest

from pipeline.common import (ModelingError, QualityError, ensure_future, horizons,
                             instant, local_created_date)
from pipeline.ingestion import Ingestor
from tests.fixtures import FixtureAPI
from tests.test_api import row
from transform.dataset_builder import DatasetBuilder
from transform.feature_engineer import FeatureEngineer


def panel_fixture(config, n=45):
    rows = []
    for i, date_value in enumerate(pd.date_range("2026-08-01", periods=n).strftime("%Y-%m-%d")):
        for j, (area, category) in enumerate(config.groups):
            rows.append({"date": date_value, "borough": area, "complaint_type_group": category,
                         "request_count": float(20 + i + 100 * j + (i % 7))})
    return pd.DataFrame(rows)


def test_calendar_lags_groups_and_no_future(config):
    panel = panel_fixture(config)
    fe = FeatureEngineer(config)
    target = "2026-09-10"
    through = "2026-09-07"
    original = fe.for_date(panel.sample(frac=1, random_state=3), target, through)
    assert not {"lag_1", "lag_2", "lag_3"}.intersection(original.columns)
    assert original.effective_horizon.eq(3).all()
    changed = panel.copy()
    changed.loc[changed.date > through, "request_count"] = 999999
    pd.testing.assert_frame_equal(original, fe.for_date(changed, target, through))
    assert original.lag_7.iloc[1] - original.lag_7.iloc[0] == 100


def test_dst_midnight_and_horizon_contract():
    assert local_created_date("2026-11-01T01:30:00") == "2026-11-01"
    assert local_created_date("2026-11-01T06:30:00Z") == "2026-11-01"
    assert local_created_date("2026-03-08T02:30:00") == "2026-03-08"
    assert local_created_date("2026-11-22T04:59:59Z") == "2026-11-21"
    assert horizons("2026-11-22", "2026-11-23", "2026-11-20") == {
        "business_horizon_days": 1, "effective_horizon_days": 3, "data_staleness_days": 2}
    context = {"target_date": "2026-11-23", "timezone": "America/New_York", "as_of_at": "2026-11-22T20:00:00Z"}
    ensure_future(context, instant("2026-11-23T04:59:59Z"))
    with pytest.raises(ModelingError, match="late_run"):
        ensure_future(context, instant("2026-11-23T05:00:00Z"))


@pytest.mark.integration
def test_empty_mature_days_snapshot_corrections_and_resume(mongo, config):
    api = FixtureAPI([row(), row("2")], config.page_size)
    ingestion = Ingestor(mongo, config, api).run("first", "a", "backfill", "2026-11-01", "2026-11-03", purpose="backtest")
    ds = DatasetBuilder(mongo, config).build(ingestion, "a")
    panel = DatasetBuilder(mongo, config).load_panel(ds["dataset_id"])
    assert panel.request_count.sum() == 2
    assert panel[panel.date == "2026-11-02"].request_count.sum() == 0
    snapshot = ingestion["snapshot_id"]
    first_observed = mongo.db.raw_current.find_one({"_id": "1"})["first_seen_at"]
    assert first_observed.year >= 2026
    api.rows[0] = row(created="2026-11-02T01:00:00.000", complaint_type="Illegal Parking", status="Closed")
    changed = Ingestor(mongo, config, api).run("second", "b", "backfill", "2026-11-01", "2026-11-03", purpose="backtest")
    ds2 = DatasetBuilder(mongo, config).build(changed, "b")
    panel2 = DatasetBuilder(mongo, config).load_panel(ds2["dataset_id"])
    assert panel2[panel2.date == "2026-11-01"].request_count.sum() == 1
    assert panel2[(panel2.date == "2026-11-02") & (panel2.complaint_type_group == "OTHER")].request_count.iloc[0] == 1
    assert mongo.db.snapshot_rows.find_one({"snapshot_id": snapshot, "unique_key": "1"})["created_day"] == "2026-11-01"
    resumed = Ingestor(mongo, config, api).run("first", "attempt2", "backfill", resume=True, purpose="backtest")
    assert resumed["as_of_at"] == ingestion["as_of_at"] and resumed["target_date"] == ingestion["target_date"]
    assert mongo.db.raw_current.count_documents({}) == 2


@pytest.mark.integration
def test_immature_incomplete_missing_are_not_zeros(mongo, config):
    api = FixtureAPI([], config.page_size)
    ingestion = Ingestor(mongo, config, api).run("missing", "a", "backfill", "2026-11-01", "2026-11-03", purpose="backtest")
    # Snapshot coverage has all three failure cases. No targets may be fabricated.
    for d, patch in [("2026-11-01", {"ingestion_complete": False}), ("2026-11-02", {"data_maturity_status": "immature"})]:
        mongo.db.snapshot_coverage.update_one({"snapshot_id": ingestion["snapshot_id"], "date": d}, {"$set": patch})
    mongo.db.snapshot_coverage.delete_one({"snapshot_id": ingestion["snapshot_id"], "date": "2026-11-03"})
    with pytest.raises(QualityError, match="No mature"):
        DatasetBuilder(mongo, config).build(ingestion, "a")
    assert all(r["request_count"] is None for r in mongo.db.daily_counts.find({}))


@pytest.mark.integration
def test_snapshot_status_changes_do_not_change_inflow(mongo, config):
    api = FixtureAPI([row()], config.page_size)
    one = Ingestor(mongo, config, api).run("one", "a", "backfill", "2026-11-01", "2026-11-01", purpose="backtest")
    api.rows = [row(status="Closed", closed_date="2026-11-05T00:00:00")]
    two = Ingestor(mongo, config, api).run("two", "b", "backfill", "2026-11-01", "2026-11-01", purpose="backtest")
    assert mongo.db.snapshots.find_one({"_id": one["snapshot_id"]})["raw_records"] == mongo.db.snapshots.find_one({"_id": two["snapshot_id"]})["raw_records"] == 1


@pytest.mark.integration
def test_daily_gap_reconciliation_old_closed_and_late_append(mongo, config):
    config.lookback_days = 2
    api = FixtureAPI([row(status="Closed")], config.page_size)
    Ingestor(mongo, config, api).run("seed", "a", "backfill", "2026-11-01", "2026-11-02", purpose="backtest")
    api.rows[0]["descriptor"] = "old closed revised"
    api.rows.append(row("late", "2026-11-01T12:00:00.000"))
    daily = Ingestor(mongo, config, api).run("daily", "b", "daily", end="2026-11-05", purpose="backtest")
    assert daily["status"] == "completed"
    assert mongo.db.raw_current.count_documents({}) == 2
    assert mongo.db.raw_current.find_one({"_id": "1"})["source_payload"]["descriptor"] == "old closed revised"
    assert mongo.db.dataset_coverage.count_documents({"ingestion_complete": True}) == 5


@pytest.mark.integration
def test_maturity_requires_separated_reads(mongo, config):
    config.maturity_min_reads = 2
    config.maturity_read_separation_hours = 12
    api = FixtureAPI([], config.page_size)
    for run_id in ("read1", "read2"):
        Ingestor(mongo, config, api).run(run_id, run_id, "backfill", "2026-11-01", "2026-11-01", purpose="backtest")
    assert mongo.db.dataset_coverage.find_one({"_id": "2026-11-01"})["data_maturity_status"] == "immature"
    mongo.db.dataset_coverage.update_one({"_id": "2026-11-01"}, {"$inc": {"qualified_reads": 0}, "$set": {"last_qualified_read_at": instant("2026-11-01T00:00:00Z")}})
    Ingestor(mongo, config, api).run("read3", "read3", "backfill", "2026-11-01", "2026-11-01", purpose="backtest")
    assert mongo.db.dataset_coverage.find_one({"_id": "2026-11-01"})["data_maturity_status"] == "mature"


@pytest.mark.integration
def test_disjoint_backfill_never_skips_daily_gap(mongo, config):
    api = FixtureAPI([], config.page_size)
    for run, value in [("early", "2026-11-01"), ("later", "2026-11-05")]:
        Ingestor(mongo, config, api).run(run, run, "backfill", value, value, purpose="backtest")
    assert mongo.db.ingestion_state.find_one({"_id": "created"})["through_date"] == "2026-11-01"
    Ingestor(mongo, config, api).run("dailygap", "dailygap", "daily", end="2026-11-05", purpose="backtest")
    assert mongo.db.ingestion_state.find_one({"_id": "created"})["through_date"] == "2026-11-05"
    assert mongo.db.dataset_coverage.count_documents({"ingestion_complete": True}) == 5
