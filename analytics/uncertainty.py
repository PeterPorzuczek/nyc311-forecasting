"""Descriptive holdout error bands, not a calibrated future coverage promise."""
import math
from collections import defaultdict
from datetime import date


def build_error_range(records, groups, horizon_days):
    expected = set(map(tuple, groups))
    daily = defaultdict(dict)
    if not expected or len(expected) != len(groups):
        return None
    for row in records:
        try:
            day = date.fromisoformat(row['date']).isoformat()
            key = (row['borough'], row['complaint_type_group'])
            values = [row['y_true'], row['y_pred']]
            if key not in expected or key in daily[day] or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                or v < 0 or int(v) != v for v in values
            ):
                return None
            daily[day][key] = int(values[0] - values[1])
        except (KeyError, ValueError, TypeError):
            return None
    if len(daily) < 20 or any(set(rows) != expected for rows in daily.values()):
        return None
    scopes = []
    for borough in ['', *sorted({g[0] for g in expected})]:
        for category in ['', *sorted({g[1] for g in expected})]:
            keys = [g for g in expected if (not borough or g[0] == borough) and (not category or g[1] == category)]
            if not keys:
                continue
            errors = sorted(abs(sum(rows[g] for g in keys)) for rows in daily.values())
            radius = errors[math.ceil(.8 * len(errors)) - 1]
            scopes.append({'borough': borough, 'category': category, 'radius': radius,
                           'sample_coverage': sum(e <= radius for e in errors) / len(errors)})
    return {'method': 'holdout_absolute_error_p80', 'days': len(daily), 'from': min(daily), 'through': max(daily),
            'horizon_days': horizon_days, 'validation_mode': 'retrospective_reconstructed', 'scopes': scopes}
