import pandas as pd
import pytest


def records():
    return pd.DataFrame([{'date': str(day.date()), 'area': area, 'category': 'issue', 'y_true': 10, 'y_pred': 12}
                         for day in pd.date_range('2026-01-01', periods=28) for area in ['a', 'b']])


@pytest.mark.parametrize('dtype', ['uint8', 'uint32', 'uint64', 'UInt64', 'int64', 'float64'])
@pytest.mark.parametrize('candidate_count,reference_count,expected', [(9, 10, 1), (10, 9, -1), (9, 12, -1)])
def test_paired_errors_do_not_wrap_unsigned_counts(dtype, candidate_count, reference_count, expected):
    from event_forecast.comparison import paired_mae_interval
    candidate, reference = records(), records()
    candidate['y_pred'] = candidate_count
    reference['y_pred'] = reference_count
    candidate = candidate.astype({'y_true': dtype, 'y_pred': dtype})
    reference = reference.astype({'y_true': dtype, 'y_pred': dtype})
    original_candidate, original_reference = candidate.copy(deep=True), reference.copy(deep=True)
    result = paired_mae_interval(candidate, reference, repeats=100)
    assert result['difference_mae'] == expected
    assert result['interval_95'] == [expected, expected]
    pd.testing.assert_frame_equal(candidate, original_candidate)
    pd.testing.assert_frame_equal(reference, original_reference)


def test_paired_blocks_keep_matching_dates_and_all_groups():
    from event_forecast.comparison import paired_mae_interval
    reference = records()
    candidate = reference.copy()
    candidate.y_pred = 11
    result = paired_mae_interval(candidate.sample(frac=1, random_state=1), reference, repeats=1000)
    assert result['difference_mae'] == -1
    assert result['interval_95'] == [-1, -1]
    assert result['days'] == 28 and result['groups'] == 2
    assert result['nonoverlapping_blocks'] == 4
    assert result['blocks_per_resample'] == 4
    assert result['unique_bootstrap_differences'] == 1
    assert len(result['daily_differences']) == 28
    assert paired_mae_interval(reference, reference, repeats=1000)['interval_95'] == [0, 0]
    assert result == paired_mae_interval(candidate, reference, repeats=1000)


@pytest.mark.parametrize('dtype,level', [('int64', 2**53), ('uint64', 2**64 - 2), ('UInt64', 2**64 - 2)])
@pytest.mark.parametrize('mode,expected', [('under', 1), ('over', 1), ('paired', -1)])
def test_large_integer_counts_preserve_unit_error_differences(dtype, level, mode, expected):
    from event_forecast.comparison import paired_mae_interval
    candidate, reference = records(), records()
    truth = 0 if mode == 'paired' else level
    candidate_count = level - 1 if mode == 'under' else level + (mode == 'over')
    reference_count = level + 1 if mode == 'paired' else truth
    for frame, prediction in [(candidate, candidate_count), (reference, reference_count)]:
        frame['y_true'] = pd.Series([truth] * len(frame), dtype=dtype)
        frame['y_pred'] = pd.Series([prediction] * len(frame), dtype=dtype)
    result = paired_mae_interval(candidate, reference, repeats=100)
    assert result['difference_mae'] == expected
    assert result['interval_95'] == [expected, expected]


def test_fourteen_days_report_only_two_weekly_blocks():
    from event_forecast.comparison import paired_mae_interval
    reference = records().iloc[:28]
    result = paired_mae_interval(reference, reference)
    assert result['days'] == 14
    assert result['nonoverlapping_blocks'] == result['blocks_per_resample'] == 2
    assert result['unique_bootstrap_differences'] == 1
    assert result['unique_difference_decimal_places'] == 12


def test_distinct_bootstrap_counts_reflect_nonconstant_daily_errors():
    from event_forecast.comparison import paired_mae_interval
    reference = records().iloc[:28].copy()
    reference.y_pred = reference.y_true
    candidate = reference.copy()
    candidate.loc[candidate.date == '2026-01-01', 'y_pred'] = 24
    result = paired_mae_interval(candidate, reference)
    assert result['difference_mae'] == 1
    assert result['interval_95'] == [0, 2]
    assert result['unique_bootstrap_differences'] == 3


@pytest.mark.parametrize('bad', ['missing', 'duplicate', 'truth', 'nan', 'gap', 'unbalanced'])
def test_paired_interval_refuses_unmatched_or_incomplete_panels(bad):
    from event_forecast.comparison import paired_mae_interval
    left, right = records(), records()
    if bad == 'missing':
        left = left.iloc[1:]
    elif bad == 'duplicate':
        left = pd.concat([left, left.iloc[[0]]])
    elif bad in ['truth', 'nan']:
        left.loc[0, 'y_true'] = 999 if bad == 'truth' else float('nan')
    elif bad == 'gap':
        left = left[left.date != '2026-01-10']
        right = right[right.date != '2026-01-10']
    else:
        left, right = left.iloc[1:], right.iloc[1:]
    with pytest.raises(ValueError):
        paired_mae_interval(left, right, repeats=1000)
