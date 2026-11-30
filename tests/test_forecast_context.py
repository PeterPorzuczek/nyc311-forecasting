from datetime import date, timedelta

import pytest

from nyc311.modeling.uncertainty import build_error_range
from nyc311.core.category_labels import combine_label
from nyc311.frontend.accuracy import summarize_accuracy


def test_range_uses_aggregate_errors_not_sum_of_group_intervals():
    records = [dict(date=(date(2026, 10, 1) + timedelta(days=i)).isoformat(), borough=b,
                    complaint_type_group='OTHER', y_pred=100, y_true=100 + sign * i)
               for i in range(28) for b, sign in [('BRONX', 1), ('QUEENS', -1)]]
    result = build_error_range(records, [('BRONX', 'OTHER'), ('QUEENS', 'OTHER')], 3)
    assert result['days'] == 28 and result['horizon_days'] == 3
    scopes = {(s['borough'], s['category']): s for s in result['scopes']}
    assert scopes['', '']['radius'] == 0
    assert scopes['BRONX', '']['radius'] == 22
    assert build_error_range(records[:-1], [('BRONX', 'OTHER'), ('QUEENS', 'OTHER')], 3) is None
    assert build_error_range(records[:20], [('BRONX', 'OTHER'), ('QUEENS', 'OTHER')], 3) is None
    assert build_error_range(records + [records[0]], [('BRONX', 'OTHER'), ('QUEENS', 'OTHER')], 3) is None


def test_public_range_projection_does_not_expose_arbitrary_metadata():
    from nyc311.frontend.model_audit import public_error_range
    source = {'method': 'holdout_absolute_error_p80', 'days': 28, 'from': '2026-10-01', 'through': '2026-10-28',
              'horizon_days': 3, 'path': 'PRIVATE', 'scopes': [{'borough': '', 'category': '', 'radius': 20, 'path': 'PRIVATE'}]}
    result = public_error_range(source)
    assert result['scopes'] == [{'borough': '', 'category': '', 'radius': 20}]
    assert 'PRIVATE' not in str(result)
    source['scopes'] *= 101
    assert public_error_range(source) is None


def label(category, count, status='mature'):
    return {'complaint_type_group': category, 'request_count': count if status == 'mature' else None,
            'observed_count': count, 'coverage_status': status, 'ingestion_complete': True}


def test_legacy_other_recombines_heat_and_preserves_admission():
    rows = [label('OTHER', 12), label('HEAT/HOT WATER', 30)]
    old, new = ['OTHER'], ['OTHER', 'HEAT/HOT WATER']
    assert combine_label(rows, 'OTHER', old, new)['request_count'] == 42
    assert combine_label(rows, 'OTHER', new, new)['request_count'] == 12
    rows[1] = label('HEAT/HOT WATER', 30, 'provisional')
    combined = combine_label(rows, 'OTHER', old, new)
    assert combined['request_count'] is None and combined['observed_count'] == 42
    assert combined['coverage_status'] != 'mature'
    assert combine_label(rows[:1], 'OTHER', old, new) is None
    assert combine_label([label('OTHER', 42)], 'OTHER', new, old) is None


def test_accuracy_deduplicates_versions_and_excludes_provisional_and_late_forecasts():
    def run(id, day, issued, pred, truth, status='admitted'):
        return dict(run_id=id, target_date=day, issued_at=issued, purpose='production', category_keys=['OTHER'],
                    borough_keys=['BRONX'], forecasts=[dict(borough='BRONX', complaint_type_group='OTHER',
                      y_pred=pred, observed_count=truth, label_status=status)])
    rows = [run('old', '2026-11-23', '2026-11-22T12:00:00Z', 500, 100),
            run('new', '2026-11-23', '2026-11-22T13:00:00Z', 120, 100),
            run('late', '2026-11-23', '2026-11-24T12:00:00Z', 100, 100),
            run('provisional', '2026-11-24', '2026-11-23T12:00:00Z', 120, 10, 'provisional'),
            run('checked', '2026-11-25', '2026-11-24T12:00:00Z', 190, 200)]
    result = summarize_accuracy(rows, today='2026-11-30')
    assert result['days'] == 2 and result['pending_days'] == 1
    assert result['wape'] == pytest.approx(30 / 300)
    assert result['mae'] == 15
    assert result['total_bias'] == 10
    assert {d['run_id'] for d in result['daily']} == {'new', 'checked'}
    rows[-1]['forecasts'].append(rows[-1]['forecasts'][0])
    assert summarize_accuracy(rows, today='2026-11-30')['days'] == 1


def test_accuracy_zero_denominator_and_other_mapping_change():
    base = dict(purpose='production', issued_at='2026-11-22T12:00:00Z', category_keys=['OTHER'], borough_keys=['BRONX'])
    old = dict(base, run_id='old', target_date='2026-11-23', forecasts=[dict(borough='BRONX', complaint_type_group='OTHER', y_pred=5, observed_count=0, label_status='admitted')])
    assert summarize_accuracy([old], today='2026-11-30')['wape'] is None
    assert summarize_accuracy([old], today='2026-11-30', category='OTHER', category_keys=['OTHER', 'HEAT/HOT WATER'])['days'] == 0


@pytest.mark.integration
def test_evaluation_and_accuracy_use_recombined_legacy_labels(mongo):
    from nyc311.modeling.evaluation import evaluate
    from nyc311.frontend.accuracy import get_accuracy
    db = mongo.db
    db.prediction_results.insert_one({'_id': 'old', 'run_id': 'old', 'status': 'completed', 'purpose': 'production',
        'target_date': '2026-11-23', 'issued_at': '2026-11-22T12:00:00Z', 'category_keys': ['OTHER'], 'borough_keys': ['BRONX']})
    db.forecasts.insert_one({'_id': 'forecast', 'forecast_run_id': 'old', 'target_date': '2026-11-23',
        'borough': 'BRONX', 'complaint_type_group': 'OTHER', 'y_pred': 50})
    db.dataset_manifests.insert_one({'_id': 'v2', 'dataset_id': 'v2', 'status': 'completed', 'as_of_at': '2026-11-27T12:00:00Z',
        'category_keys': ['OTHER', 'HEAT/HOT WATER']})
    for category, count in [('OTHER', 12), ('HEAT/HOT WATER', 30)]:
        db.daily_counts.insert_one({'dataset_id': 'v2', 'date': '2026-11-23', 'borough': 'BRONX', **label(category, count)})
    assert evaluate(mongo, 'old', 'v2')['evaluated'] == 1
    result = get_accuracy(db, '2026-11-30')
    assert result['days'] == 1 and result['daily'][0]['observed'] == 42
    assert result['wape'] == pytest.approx(8 / 42)
    # A later provisional revision must invalidate the earlier accepted counts.
    db.forecast_evaluations.insert_one({'forecast_id': 'forecast', 'label_version': 'later',
        'label_as_of_at': '2026-11-28T12:00:00Z', 'evaluated_at': '2026-11-28T12:00:00Z',
        'y_true': None, 'observed_count': 20, 'label_status': 'provisional'})
    assert get_accuracy(db, '2026-11-30')['days'] == 0


@pytest.mark.integration
def test_backfill_is_dry_by_default_idempotent_and_checks_provenance(mongo, tmp_path):
    import json
    from nyc311.modeling.backfill_error_range import backfill
    records = [dict(date=(date(2026, 10, 1) + timedelta(days=i)).isoformat(), borough='BRONX',
                    complaint_type_group='OTHER', y_pred=100, y_true=100 + i) for i in range(28)]
    folder = tmp_path / 'selection'
    folder.mkdir()
    (folder / 'holdout_predictions.json').write_text(json.dumps(records))
    mongo.db.models.insert_one({'_id': 'model', 'status': 'completed', 'selection_run_id': 'selection',
        'holdout_dates': [r['date'] for r in records], 'trained_through': '2026-10-28',
        'availability_lag_days': 2, 'composition': {'groups': 1}})
    mongo.db.forecasts.insert_one({'forecast_run_id': 'selection', 'model_id': 'model', 'borough': 'BRONX',
        'complaint_type_group': 'OTHER'})
    assert backfill(mongo.db, 'model', tmp_path)['applied'] == 0
    assert 'error_range' not in mongo.db.models.find_one({'_id': 'model'})
    assert backfill(mongo.db, 'model', tmp_path, True)['applied'] == 1
    assert backfill(mongo.db, 'model', tmp_path, True)['applied'] == 0
    records[0]['date'] = '2026-10-29'
    (folder / 'holdout_predictions.json').write_text(json.dumps(records))
    with pytest.raises(ValueError, match='dates'):
        backfill(mongo.db, 'model', tmp_path, True)
