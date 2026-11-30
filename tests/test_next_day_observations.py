from datetime import datetime, timezone

import pytest

from nyc311.modeling.evaluation import evaluate
from nyc311.ingestion.service import Ingestor
from nyc311.workflow import current_snapshot, fetch_current
from nyc311.frontend.app import get_results
from tests.fixtures import FixtureAPI
from tests.test_api import row
from nyc311.preparation.dataset_builder import DatasetBuilder


@pytest.mark.integration
def test_yesterdays_observations_are_visible_before_admission(mongo, config, monkeypatch):
    config.maturity_min_reads = 2
    config.maturity_read_separation_hours = 12
    config.page_size = 50
    now = datetime(2026, 11, 23, 15, tzinfo=timezone.utc)
    for module in ('nyc311.ingestion.service', 'nyc311.core.manifests', 'nyc311.preparation.dataset_builder'):
        monkeypatch.setattr(module + '.utcnow', lambda: now)
    api = FixtureAPI([row(str(h), f'2026-11-23T{h:02}:00:00') for h in range(24)]
                     + [row('today', '2026-11-24T00:00:00')], config.page_size)
    monkeypatch.setattr('nyc311.ingestion.service.NYC311Scraper', lambda cfg: api)
    Ingestor(mongo, config, api).run('history', 'seed', 'backfill', '2026-11-20', '2026-11-22',
                                   origin='2026-11-23', purpose='backtest')
    db = mongo.db
    db.prediction_results.insert_one({'_id': 'forecast', 'run_id': 'forecast', 'status': 'completed', 'issued_at': now})
    for i, (borough, category) in enumerate(config.groups):
        db.forecasts.insert_one({'_id': str(i), 'forecast_run_id': 'forecast', 'target_date': '2026-11-23',
            'borough': borough, 'complaint_type_group': category, 'y_pred': 30 if category == 'Noise - Residential' else 0})
    original = list(db.forecasts.find().sort('_id', 1))
    now = datetime(2026, 11, 24, 15, tzinfo=timezone.utc)
    result = fetch_current(mongo, config, 'next-day', 'first', now)
    builder = DatasetBuilder(mongo, config)
    dataset = builder.build(result['ingestion'], 'first')
    evaluation = evaluate(mongo, 'forecast', dataset['dataset_id'])
    displayed = get_results(db, run_id='forecast')[0]
    assert displayed['observed_total'] == 24
    assert displayed['actual_status'] == 'provisional'
    assert displayed['actual_metrics']['n'] == evaluation['metrics']['n'] == 0
    assert displayed['actual_metrics']['mae'] is None
    assert all(f['y_true'] is None for f in displayed['forecasts'])
    assert {f['label_status'] for f in displayed['forecasts']} == {'provisional'}
    assert {f['label_quality']['reasons'][0] for f in displayed['forecasts']} == {'minimum_age_not_reached'}
    assert db.raw_current.find_one({'_id': 'today'}) is None
    assert dataset['data_through_date'] == '2026-11-22'
    assert builder.load_panel(dataset['dataset_id'])['date'].max() == '2026-11-22'
    first_snapshot = current_snapshot(mongo, config, now)
    assert first_snapshot['end_date'] == '2026-11-23'
    assert first_snapshot['provisional_days'] == ['2026-11-23']
    assert fetch_current(mongo, config, 'verification', 'same-day', now)['api_requests'] == 0
    assert db.dataset_coverage.find_one({'date': '2026-11-23'})['qualified_reads'] == 1

    now = datetime(2026, 11, 25, 15, tzinfo=timezone.utc)
    result = fetch_current(mongo, config, 'checked', 'second', now)
    dataset = builder.build(result['ingestion'], 'second')
    evaluation = evaluate(mongo, 'forecast', dataset['dataset_id'])
    displayed = get_results(db, run_id='forecast')[0]
    assert displayed['observed_total'] == 24
    assert displayed['actual_status'] == 'admitted'
    assert displayed['actual_metrics']['n'] == evaluation['metrics']['n'] == len(config.groups)
    assert displayed['actual_metrics']['mae'] == 3
    assert dataset['data_through_date'] == '2026-11-23'
    assert builder.load_panel(dataset['dataset_id'])['date'].max() == '2026-11-23'
    assert db.dataset_coverage.find_one({'date': '2026-11-23'})['qualified_reads'] == 2
    assert list(db.forecasts.find().sort('_id', 1)) == original


@pytest.mark.integration
@pytest.mark.parametrize('utc_hour,end_date', [(2, '2026-11-22'), (15, '2026-11-23')])
def test_snapshot_freshness_uses_the_previous_new_york_day(mongo, config, monkeypatch, utc_hour, end_date):
    now = datetime(2026, 11, 24, utc_hour, tzinfo=timezone.utc)
    for module in ('nyc311.ingestion.service', 'nyc311.core.manifests', 'nyc311.preparation.dataset_builder'):
        monkeypatch.setattr(module + '.utcnow', lambda: now)
    importer = Ingestor(mongo, config, FixtureAPI([], config.page_size))
    old = importer.run('old-cutoff', 'old', 'backfill', '2026-11-19', '2026-11-21', purpose='backtest')
    assert current_snapshot(mongo, config, now) is None
    current = importer.run('yesterday', 'new', 'backfill', '2026-11-19', end_date, purpose='backtest')
    snapshot = current_snapshot(mongo, config, now)
    assert snapshot is not None
    assert snapshot['snapshot_id'] == current['snapshot_id'] != old['snapshot_id']
    assert snapshot['end_date'] == end_date
    assert snapshot['provisional_days'] == [end_date]


@pytest.mark.integration
@pytest.mark.parametrize('end_date', ['2026-11-22', '2026-11-23'])
def test_provisional_tail_preserves_the_full_training_window(mongo, config, monkeypatch, end_date):
    from nyc311.modeling.validation import date_folds
    config.max_training_days = 23
    config.validate()
    now = datetime(2026, 11, 24, 15, tzinfo=timezone.utc)
    for module in ('nyc311.ingestion.service', 'nyc311.core.manifests', 'nyc311.preparation.dataset_builder'):
        monkeypatch.setattr(module + '.utcnow', lambda: now)
    ingestion = Ingestor(mongo, config, FixtureAPI([], config.page_size)).run(
        'full-window', 'one', 'backfill', '2026-10-15', end_date, purpose='backtest')
    builder = DatasetBuilder(mongo, config)
    dataset = builder.build(ingestion, 'one')
    panel = builder.load_panel(dataset['dataset_id'])
    assert panel['date'].nunique() == 23
    assert panel['date'].min() == dataset['start_date'] == '2026-10-31'
    assert panel['date'].max() == dataset['data_through_date'] == '2026-11-22'
    folds, holdout = date_folds(panel, config)
    assert len(folds) == 2 and all(len(fold) == 2 for fold in folds)
    assert len(holdout) == 3
