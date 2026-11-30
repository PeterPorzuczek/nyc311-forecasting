"""Attach an empirical range to one existing model from its verified holdout JSON.

Dry run by default. Does not change forecasts, model selection or fitted artifacts.
"""
import argparse
import hashlib
import json
from pathlib import Path

from analytics.uncertainty import build_error_range
from load.mongo_client import MongoDBHandler
from pipeline.common import identifier, load_config


def backfill(db, model_id, run_root, apply=False):
    metadata = db.models.find_one({'_id': model_id, 'status': 'completed'})
    if not metadata:
        raise ValueError('Model not found')
    source = identifier(metadata['selection_run_id'])
    base = Path(run_root).resolve()
    path = (base / source / 'holdout_predictions.json').resolve()
    if base not in path.parents or path.stat().st_size > 4_000_000:
        raise ValueError('Untrusted or oversized holdout artifact')
    data = path.read_bytes()
    records = json.loads(data)
    if {r['date'] for r in records} != set(metadata['holdout_dates']):
        raise ValueError('Holdout dates do not match saved model')
    forecasts = list(db.forecasts.find({'forecast_run_id': source, 'model_id': model_id},
                                      {'borough': 1, 'complaint_type_group': 1}))
    groups = [(r['borough'], r['complaint_type_group']) for r in forecasts]
    if len(groups) != metadata.get('composition', {}).get('groups'):
        raise ValueError('Cannot verify holdout group coverage')
    result = build_error_range(records, groups, metadata['availability_lag_days'] + 1)
    if not result or result['through'] > metadata['trained_through']:
        raise ValueError('Insufficient or inconsistent holdout evidence')
    changed = 0
    if apply and not metadata.get('error_range'):
        changed = db.models.update_one({'_id': model_id, 'error_range': {'$exists': False}},
            {'$set': {'error_range': result, 'error_range_artifact_sha256': hashlib.sha256(data).hexdigest()}}).modified_count
    return {'model_id': model_id, 'selection_run_id': source, 'days': result['days'], 'scopes': len(result['scopes']),
            'city_radius': next(s['radius'] for s in result['scopes'] if not s['borough'] and not s['category']),
            'applied': changed, 'already_present': bool(metadata.get('error_range'))}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-id', required=True)
    parser.add_argument('--run-root', required=True)
    parser.add_argument('--config', default='config/production.json')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    store = MongoDBHandler(load_config(args.config))
    try:
        print(json.dumps(backfill(store.db, args.model_id, args.run_root, args.apply)))
    finally:
        store.close()
