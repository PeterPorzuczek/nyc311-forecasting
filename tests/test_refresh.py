from datetime import timedelta

import pytest

from nyc311.core.common import utcnow
from nyc311.ingestion.service import Ingestor
from nyc311.workflow import current_snapshot, fetch_current
from tests.fixtures import FixtureAPI


@pytest.mark.integration
def test_current_fetch_is_noop_and_revisions_or_next_day_invalidate(mongo, config, monkeypatch):
    now = utcnow()
    from zoneinfo import ZoneInfo
    end = now.astimezone(ZoneInfo(config.business_timezone)).date() - timedelta(days=config.source_completed_lag_days)
    start = end - timedelta(days=2)
    ingestion = Ingestor(mongo, config, FixtureAPI([], config.page_size)).run(
        'fresh-source', 'one', 'backfill', start.isoformat(), end.isoformat(), purpose='backtest')
    assert current_snapshot(mongo, config, now)['snapshot_id'] == ingestion['snapshot_id']
    def no_network(*args, **kwargs):
        raise AssertionError('A current snapshot must not call the importer')
    monkeypatch.setattr(Ingestor, 'run', no_network)
    result = fetch_current(mongo, config, 'new-fetch', 'two', now)
    assert result['api_requests'] == result['fetched'] == 0
    assert mongo.db.pipeline_runs.count_documents({}) == 1
    assert current_snapshot(mongo, config, now + timedelta(days=1)) is None
    mongo.db.dataset_coverage.update_one({'date': end.isoformat()}, {'$set': {'ingestion_complete': False}})
    assert current_snapshot(mongo, config, now) is None
    mongo.db.dataset_coverage.update_one({'date': end.isoformat()}, {'$set': {'ingestion_complete': True}, '$inc': {'version': 1}})
    assert current_snapshot(mongo, config, now) is None


@pytest.mark.integration
def test_trailing_provisional_day_uses_last_admitted_cutoff(mongo, config):
    from zoneinfo import ZoneInfo
    now = utcnow()
    end = now.astimezone(ZoneInfo(config.business_timezone)).date() - timedelta(days=config.source_completed_lag_days)
    start = end - timedelta(days=2)
    ingestion = Ingestor(mongo, config, FixtureAPI([], config.page_size)).run(
        'trailing', 'one', 'backfill', start.isoformat(), end.isoformat(), purpose='backtest')
    for collection in (mongo.db.dataset_coverage, mongo.db.snapshot_coverage):
        collection.update_one({'date': end.isoformat()}, {'$set': {'data_maturity_status': 'immature'}})
    snap = current_snapshot(mongo, config, now)
    assert snap['snapshot_id'] == ingestion['snapshot_id']
    assert snap['data_through_date'] == (end - timedelta(days=1)).isoformat()
    assert snap['provisional_days'] == [end.isoformat()]
    for collection in (mongo.db.dataset_coverage, mongo.db.snapshot_coverage):
        collection.update_one({'date': start.isoformat()}, {'$set': {'data_maturity_status': 'immature'}})
    assert current_snapshot(mongo, config, now) is None


@pytest.mark.integration
def test_forced_refresh_requires_new_identity_and_bypasses_snapshot(mongo, config, monkeypatch):
    from zoneinfo import ZoneInfo
    from nyc311.core.common import ConfigError
    now = utcnow()
    end = now.astimezone(ZoneInfo(config.business_timezone)).date() - timedelta(days=config.source_completed_lag_days)
    start = end - timedelta(days=1)
    Ingestor(mongo, config, FixtureAPI([], config.page_size)).run(
        'old', 'one', 'backfill', start.isoformat(), end.isoformat(), purpose='backtest')
    with pytest.raises(ConfigError, match='immutable'):
        fetch_current(mongo, config, 'old', 'two', now, force_refresh=True)
    def fetch_again(self, run_id, *args, **kwargs):
        assert run_id == 'new'
        raise RuntimeError('source reread attempted')
    monkeypatch.setattr(Ingestor, 'run', fetch_again)
    with pytest.raises(RuntimeError, match='source reread'):
        fetch_current(mongo, config, 'new', 'two', now, force_refresh=True)


@pytest.mark.integration
def test_missing_coverage_or_failed_ingestion_cannot_skip(mongo, config):
    from zoneinfo import ZoneInfo
    now = utcnow()
    end = now.astimezone(ZoneInfo(config.business_timezone)).date() - timedelta(days=config.source_completed_lag_days)
    start = end - timedelta(days=1)
    ingestion = Ingestor(mongo, config, FixtureAPI([], config.page_size)).run(
        'fresh-source', 'one', 'backfill', start.isoformat(), end.isoformat(), purpose='backtest')
    mongo.db.manifests.update_one({'_id': ingestion['_id']}, {'$set': {'status': 'failed'}})
    assert current_snapshot(mongo, config, now) is None
    mongo.db.manifests.update_one({'_id': ingestion['_id']}, {'$set': {'status': 'completed'}})
    mongo.db.snapshot_coverage.delete_one({'snapshot_id': ingestion['snapshot_id']})
    assert current_snapshot(mongo, config, now) is None


@pytest.mark.integration
def test_model_rejects_another_snapshot_before_creating_a_run(mongo, config):
    from zoneinfo import ZoneInfo
    from nyc311.core.common import QualityError
    from nyc311.workflow import refresh_model
    end = utcnow().astimezone(ZoneInfo(config.business_timezone)).date() - timedelta(days=config.source_completed_lag_days)
    start = end - timedelta(days=1)
    Ingestor(mongo, config, FixtureAPI([], config.page_size)).run(
        'completed-source', 'one', 'backfill', start.isoformat(), end.isoformat(), purpose='backtest')
    with pytest.raises(QualityError, match='upstream fetch snapshot'):
        refresh_model(mongo, config, 'must-not-start', 'two', snapshot_id='another-snapshot')
    assert mongo.db.pipeline_runs.find_one({'_id': 'must-not-start'}) is None
