"""Bounded live accuracy of forecasts published before their target day."""
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

LEGACY_CATEGORIES = ['Blocked Driveway', 'Illegal Parking', 'Noise - Commercial',
                     'Noise - Residential', 'Noise - Street/Sidewalk', 'OTHER']
BOROUGHS = ['BRONX', 'BROOKLYN', 'MANHATTAN', 'QUEENS', 'STATEN ISLAND', 'UNKNOWN']


def prospective(run, business_timezone='America/New_York'):
    try:
        issued = run['issued_at']
        if not isinstance(issued, datetime):
            issued = datetime.fromisoformat(str(issued).replace('Z', '+00:00'))
        if issued.tzinfo is None:  # PyMongo's default BSON UTC representation.
            issued = issued.replace(tzinfo=timezone.utc)
        target = date.fromisoformat(run['target_date'])
        deadline = datetime.combine(target, datetime.min.time(), ZoneInfo(business_timezone))
        return issued if issued < deadline else None
    except (KeyError, ValueError, TypeError):
        return None


def summarize_accuracy(runs, today, borough='', category='', category_keys=None, business_timezone='America/New_York'):
    start = (date.fromisoformat(today) - timedelta(days=89)).isoformat()
    latest = {}
    for run in runs:
        issued = prospective(run, business_timezone)
        target = run.get('target_date', '')
        if run.get('purpose') != 'production' or not issued or not start <= target <= today:
            continue
        rank = (issued, run['run_id'])
        if target not in latest or rank > latest[target][0]:
            latest[target] = (rank, run)
    daily, pending, excluded = [], 0, 0
    absolute, count, observed_sum, predicted_sum = 0, 0, 0, 0
    for target, (_, run) in sorted(latest.items()):
        cats = run.get('category_keys') or LEGACY_CATEGORIES
        areas = run.get('borough_keys') or BOROUGHS
        if (category and category not in cats) or (borough and borough not in areas) or (
            category == 'OTHER' and category_keys and set(category_keys) != set(cats)
        ):
            excluded += 1
            continue
        expected = {(b, c) for b in ([borough] if borough else areas) for c in ([category] if category else cats)}
        rows = [r for r in run.get('forecasts', []) if (not borough or r['borough'] == borough)
                and (not category or r['complaint_type_group'] == category)]
        def valid_count(n):
            return isinstance(n, int) and not isinstance(n, bool) and n >= 0
        if not expected or len(rows) != len(expected) or {(r['borough'], r['complaint_type_group']) for r in rows} != expected or any(
            r.get('label_status') != 'admitted' or not valid_count(r.get('observed_count')) or not valid_count(r.get('y_pred')) for r in rows
        ):
            pending += 1
            continue
        truth, prediction = sum(r['observed_count'] for r in rows), sum(r['y_pred'] for r in rows)
        errors = sum(abs(r['y_pred'] - r['observed_count']) for r in rows)
        daily.append({'date': target, 'run_id': run['run_id'], 'forecast': prediction, 'observed': truth,
                      'total_error': prediction - truth, 'total_error_fraction': (prediction - truth) / truth if truth else None,
                      'wape': errors / truth if truth else None})
        absolute += errors
        count += len(rows)
        observed_sum += truth
        predicted_sum += prediction
    return {'days': len(daily), 'pending_days': pending, 'excluded_days': excluded, 'window_from': start, 'window_through': today,
            'from': daily[0]['date'] if daily else None, 'through': daily[-1]['date'] if daily else None,
            'wape': absolute / observed_sum if observed_sum else None, 'mae': absolute / count if count else None,
            'total_bias': predicted_sum - observed_sum if count else None, 'rows': count, 'daily': daily,
            'borough': borough, 'category': category}


def get_accuracy(db, today, borough='', category='', category_keys=None, business_timezone='America/New_York'):
    start = (date.fromisoformat(today) - timedelta(days=89)).isoformat()
    runs = list(db.prediction_results.find({'status': 'completed', 'purpose': 'production',
        'target_date': {'$gte': start, '$lte': today}},
        {'run_id': 1, 'target_date': 1, 'issued_at': 1, 'purpose': 1, 'category_keys': 1, 'borough_keys': 1})
        .sort([('target_date', -1), ('issued_at', -1), ('_id', 1)]).limit(1001))
    if len(runs) > 1000:
        raise ValueError('Too many publication versions in accuracy window')
    # Discard superseded or retrospective versions before querying their evaluations.
    latest = {}
    for run in runs:
        issued = prospective(run, business_timezone)
        if issued:
            target = run['target_date']
            if target not in latest or (issued, run['run_id']) > (prospective(latest[target], business_timezone), latest[target]['run_id']):
                latest[target] = run
    selected = list(latest.values())
    rows = list(db.forecasts.find({'forecast_run_id': {'$in': [r['run_id'] for r in selected]}},
        {'forecast_run_id': 1, 'borough': 1, 'complaint_type_group': 1, 'y_pred': 1}).limit(22501))
    if len(rows) > 22500:
        raise ValueError('Too many forecast rows')
    evaluations = {r['_id']: r['label'] for r in db.forecast_evaluations.aggregate([
        {'$match': {'forecast_id': {'$in': [r['_id'] for r in rows]}}},
        {'$sort': {'label_as_of_at': -1, 'evaluated_at': -1, '_id': 1}},
        {'$group': {'_id': '$forecast_id', 'label': {'$first': {'label_status': '$label_status',
            'observed_count': '$observed_count', 'y_true': '$y_true'}}}},
    ], maxTimeMS=5000)} if rows else {}
    grouped = defaultdict(list)
    for row in rows:
        label = evaluations.get(row['_id'], {})
        grouped[row['forecast_run_id']].append({**row, 'observed_count': label.get('observed_count', label.get('y_true')),
                                                'label_status': label.get('label_status', 'admitted' if label else 'unavailable')})
    return summarize_accuracy([{**r, 'forecasts': grouped[r['run_id']]} for r in selected], today,
                              borough, category, category_keys, business_timezone)
