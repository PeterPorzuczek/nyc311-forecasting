from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from nyc311.core.common import QualityError, utcnow
from nyc311.ingestion.service import Ingestor
from nyc311.workflow import verify_forecast
from tests.fixtures import FixtureAPI
from nyc311.preparation.dataset_builder import DatasetBuilder


@pytest.fixture
def publication(mongo, config):
    today = utcnow().astimezone(ZoneInfo(config.business_timezone)).date()
    end = today - timedelta(days=config.source_completed_lag_days)
    start = today - timedelta(days=config.maturity_days)
    ingestion = Ingestor(mongo, config, FixtureAPI([], config.page_size)).run(
        'source', 'one', 'backfill', start.isoformat(), end.isoformat(), purpose='backtest')
    dataset = DatasetBuilder(mongo, config).build(ingestion, 'two')
    snapshot = dataset['snapshot_id']
    target = (today + timedelta(days=1)).isoformat()
    db = mongo.db
    db.pipeline_runs.insert_one({'_id': 'forecast', 'config_hash': config.hash, 'target_date': target,
        'timezone': config.business_timezone, 'purpose': 'production'})
    total = 7 * len(config.groups)
    db.manifests.insert_one({'_id': 'forecast:prediction', 'status': 'completed', 'snapshot_id': snapshot,
        'config_hash': config.hash, 'dataset_id': dataset['dataset_id'], 'forecast_total': total})
    db.prediction_results.insert_one({'_id': 'forecast', 'status': 'completed',
        'dataset_id': dataset['dataset_id'], 'forecast_total': total})
    for i, (borough, category) in enumerate(config.groups):
        group = {'borough': borough, 'complaint_type_group': category}
        db.forecasts.insert_one({'_id': str(i), 'forecast_run_id': 'forecast', 'snapshot_id': snapshot,
            'dataset_id': dataset['dataset_id'], 'target_date': target, 'y_pred': 7, **group})
        db.diagnostics.insert_one({'_id': str(i), 'run_id': 'forecast', **group})
    return snapshot


@pytest.mark.integration
def test_complete_publication_verifies_without_changing_predictions(mongo, config, publication):
    before = list(mongo.db.forecasts.find())
    result = verify_forecast(mongo, config, 'forecast', publication)
    assert result['status'] == 'completed'
    assert result['forecast_rows'] == result['diagnostic_rows'] == len(config.groups)
    assert list(mongo.db.forecasts.find()) == before


@pytest.mark.integration
@pytest.mark.parametrize('fault', ['source_changed', 'incomplete_fetch', 'missing_forecast', 'missing_diagnostic',
                                  'unfinished_model', 'wrong_snapshot', 'negative_count', 'wrong_total'])
def test_verification_blocks_frontend_for_inconsistent_publication(mongo, config, publication, fault):
    db = mongo.db
    if fault == 'source_changed':
        db.dataset_coverage.update_one({}, {'$inc': {'version': 1}})
    elif fault == 'incomplete_fetch':
        db.manifests.update_one({'_id': 'source:ingestion'}, {'$set': {'status': 'failed'}})
    elif fault == 'missing_forecast':
        db.forecasts.delete_one({'_id': '0'})
    elif fault == 'missing_diagnostic':
        db.diagnostics.delete_one({'_id': '0'})
    elif fault == 'unfinished_model':
        db.prediction_results.update_one({'_id': 'forecast'}, {'$set': {'status': 'running'}})
    elif fault == 'wrong_snapshot':
        db.forecasts.update_one({'_id': '0'}, {'$set': {'snapshot_id': 'different'}})
    elif fault == 'negative_count':
        db.forecasts.update_one({'_id': '0'}, {'$set': {'y_pred': -1}})
    elif fault == 'wrong_total':
        db.prediction_results.update_one({'_id': 'forecast'}, {'$inc': {'forecast_total': 1}})
    with pytest.raises(QualityError):
        verify_forecast(mongo, config, 'forecast', publication)
