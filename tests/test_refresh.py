"""Freshness must distinguish certified empty days from missing/partial imports."""
from datetime import timedelta

import pytest

from pipeline.common import utcnow
from pipeline.ingestion import Ingestor
from pipeline.refresh import current_snapshot, fetch_current
from tests.fixtures import FixtureAPI


@pytest.mark.integration
def test_current_fetch_is_noop_and_revisions_or_next_day_invalidate(mongo, config, monkeypatch):
    now = utcnow()
    from zoneinfo import ZoneInfo
    end = now.astimezone(ZoneInfo(config.business_timezone)).date() - timedelta(days=config.maturity_days)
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
def test_missing_coverage_or_failed_ingestion_cannot_skip(mongo, config):
    from zoneinfo import ZoneInfo
    now = utcnow()
    end = now.astimezone(ZoneInfo(config.business_timezone)).date() - timedelta(days=config.maturity_days)
    ingestion = Ingestor(mongo, config, FixtureAPI([], config.page_size)).run(
        'fresh-source', 'one', 'backfill', end.isoformat(), end.isoformat(), purpose='backtest')
    mongo.db.manifests.update_one({'_id': ingestion['_id']}, {'$set': {'status': 'failed'}})
    assert current_snapshot(mongo, config, now) is None
    mongo.db.manifests.update_one({'_id': ingestion['_id']}, {'$set': {'status': 'completed'}})
    mongo.db.snapshot_coverage.delete_one({'snapshot_id': ingestion['snapshot_id']})
    assert current_snapshot(mongo, config, now) is None
