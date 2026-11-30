from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from event_forecast.config import experiment_config
from nyc311.core.common import Config, ModelingError
from nyc311.modeling.output import integer_counts
from nyc311.modeling.selection import ModelSelector
from nyc311.modeling.validation import candidate_names, make_model
from nyc311.preparation.feature_engineer import FeatureEngineer


def event_config():
    return experiment_config({'areas': ['a'], 'categories': ['bug'], 'groups': [['a', 'bug']],
                              'timezone': 'UTC', 'holiday_calendar': 'none',
                              'experiment': {'extra_baselines': ['rolling_mean28']}})


def panel():
    return pd.DataFrame({'date': pd.date_range('2026-01-01', periods=35).strftime('%Y-%m-%d'),
                         'borough': 'a', 'complaint_type_group': 'bug', 'request_count': np.arange(35)})


def test_rolling_mean_uses_28_calendar_days_through_cutoff():
    cfg = event_config()
    data = panel()
    model = make_model('rolling_mean28', cfg).fit(data)
    assert model.predict(data, '2026-02-03', '2026-01-31').tolist() == [16.5]
    assert integer_counts(model.predict(data, '2026-02-03', '2026-01-31')).tolist() == [17]
    data.loc[data.date > '2026-01-31', 'request_count'] = 99999
    assert model.predict(data, '2026-02-03', '2026-01-31').tolist() == [16.5]


@pytest.mark.parametrize('bad', ['missing', 'nan', 'duplicate', 'negative'])
def test_level_baseline_refuses_incomplete_or_invalid_window(bad):
    data = panel()
    if bad == 'missing':
        data = data.drop(index=10)
    elif bad == 'duplicate':
        data = pd.concat([data, data.iloc[[10]]])
    else:
        data.loc[10, 'request_count'] = np.nan if bad == 'nan' else -1
    with pytest.raises(ModelingError):
        make_model('rolling_mean28', event_config()).predict(data, '2026-02-03', '2026-01-31')


def test_level_baseline_is_opt_in_and_counts_as_a_baseline():
    cfg = event_config()
    assert 'rolling_mean28' not in candidate_names(Config())
    with pytest.raises(ModelingError):
        make_model('rolling_mean28', Config())
    results = [{'candidate': name, 'status': 'ok', 'metrics': {'mae': value}} for name, value in
               [('seasonal_naive', 6.2), ('weekday_mean4', 4.95), ('rolling_mean28', 4.23), ('catboost_poisson', 4.2)]]
    result = ModelSelector(cfg).select(results)
    assert result['baseline'] == result['selected_model'] == 'rolling_mean28'
    assert result['selection_reason'] == 'catboost_gain_below_threshold'


def test_neutral_feature_schema_retains_the_same_values():
    cfg = event_config()
    assert cfg.source == 'event-count-csv' and cfg.endpoint == ''
    generic = FeatureEngineer(replace(cfg, feature_schema_version='event-count-features-v3'))
    legacy = FeatureEngineer(replace(cfg, feature_schema_version='nyc311-features-v3'))
    pd.testing.assert_frame_equal(generic.for_date(panel(), '2026-02-03', '2026-01-31'),
                                  legacy.for_date(panel(), '2026-02-03', '2026-01-31'))


def test_event_config_rejects_unknown_extra_baseline():
    with pytest.raises(ValueError):
        experiment_config({'areas': ['a'], 'categories': ['bug'], 'groups': [['a', 'bug']],
                           'timezone': 'UTC', 'holiday_calendar': 'none',
                           'experiment': {'extra_baselines': ['invented']}})
