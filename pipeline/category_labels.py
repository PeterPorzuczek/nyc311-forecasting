"""Preserve the meaning of older OTHER forecasts across category splits."""


def combine_label(rows, category, forecast_categories, dataset_categories):
    old, new = set(forecast_categories), set(dataset_categories)
    # A coarser dataset cannot recover a newly separated type or the reduced OTHER.
    if not old <= new or category not in old:
        return None
    required = {category} | (new - old if category == 'OTHER' else set())
    selected = [row for row in rows if row['complaint_type_group'] in required]
    if len(selected) != len(required) or {r['complaint_type_group'] for r in selected} != required:
        return None
    if len(selected) == 1:
        return selected[0]
    mature = all(r.get('coverage_status') == 'mature' and r.get('request_count') is not None for r in selected)
    complete = all(r.get('ingestion_complete') for r in selected)
    observed = [r.get('observed_count') for r in selected]
    return {**selected[0], 'complaint_type_group': category,
            'request_count': sum(r['request_count'] for r in selected) if mature else None,
            'observed_count': sum(observed) if complete and all(v is not None for v in observed) else None,
            'coverage_status': 'mature' if mature else 'missing_or_immature', 'ingestion_complete': complete,
            'label_quality': {'category_reaggregation': sorted(required), 'components': [r.get('label_quality') for r in selected]}}
