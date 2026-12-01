import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd


def paired_mae_interval(candidate, reference, block_days=7, repeats=10000, seed=42):
    keys = ['date', 'area', 'category']
    frames = []
    for frame in [candidate, reference]:
        if not set([*keys, 'y_true', 'y_pred']).issubset(frame.columns) or frame[keys].isna().any().any():
            raise ValueError('Matched prediction records are required')
        if frame.duplicated(keys).any():
            raise ValueError('Duplicate group and date')
        values = frame[['y_true', 'y_pred']].to_numpy(dtype=float)
        if not np.isfinite(values).all() or (values < 0).any():
            raise ValueError('Finite nonnegative observations and predictions are required')
        frames.append(frame.set_index(keys).sort_index())
    left, right = frames
    if not left.index.equals(right.index) or not np.array_equal(left.y_true, right.y_true):
        raise ValueError('Candidates must have identical observation keys and values')
    # Python integer arithmetic avoids unsigned wrap and float precision loss.
    left_error = (left.y_pred.astype(object) - left.y_true.astype(object)).abs()
    right_error = (right.y_pred.astype(object) - right.y_true.astype(object)).abs()
    error = (left_error - right_error).astype(float)
    daily = error.groupby(level='date').mean()
    counts = error.groupby(level='date').size()
    groups = len(error.index.droplevel('date').unique())
    dates = pd.to_datetime(daily.index)
    n = len(daily)
    if (n < 2 or not (counts == groups).all()
            or not dates.equals(pd.date_range(dates.min(), dates.max()))):
        raise ValueError('Consecutive dates and the same groups on every date are required')
    if type(block_days) is not int or not 1 <= block_days <= n // 2 or type(repeats) is not int or repeats < 100:
        raise ValueError('Use at least two blocks and at least 100 bootstrap replicates')
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n, size=(repeats, (n + block_days - 1) // block_days))
    indices = ((starts[:, :, None] + np.arange(block_days)) % n).reshape(repeats, -1)[:, :n]
    draws = daily.to_numpy()[indices].mean(axis=1)
    return {'method': 'paired_circular_date_block_percentile_bootstrap', 'difference_order': 'candidate_minus_reference',
            'difference_mae': float(daily.mean()), 'interval_95': np.quantile(draws, [.025, .975]).tolist(),
            'block_days': block_days, 'repeats': repeats, 'seed': seed, 'days': n, 'groups': groups,
            'nonoverlapping_blocks': n // block_days,
            'blocks_per_resample': starts.shape[1],
            'unique_bootstrap_differences': int(np.unique(np.round(draws, 12)).size),
            'unique_difference_decimal_places': 12,
            'daily_differences': [{'date': str(date), 'difference': float(value)} for date, value in daily.items()],
            'limitations': ['Conditional on the recorded forecasts and fixed comparison',
                            'Does not account for model search or repair retrospective selection bias',
                            'Short periods and nonstationarity limit interval reliability',
                            'All groups are resampled together within each date block']}


def main(argv=None):
    parser = argparse.ArgumentParser(description='Compare matched errors with paired date block resampling')
    parser.add_argument('--predictions', type=Path, required=True)
    parser.add_argument('--candidate', required=True)
    parser.add_argument('--reference', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    records = pd.read_csv(args.predictions)
    report = paired_mae_interval(records[records.candidate == args.candidate], records[records.candidate == args.reference])
    report.update(candidate=args.candidate, reference=args.reference,
                  predictions_sha256=hashlib.sha256(args.predictions.read_bytes()).hexdigest())
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(json.dumps({key: report[key] for key in ['candidate', 'reference', 'difference_mae', 'interval_95']}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
