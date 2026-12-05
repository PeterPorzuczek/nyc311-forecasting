import json
from pathlib import Path

import numpy as np
import pytest

from nyc311.core.common import Config, ConfigError, ModelingError
from nyc311.modeling.count_model import GlobalCountModel
from nyc311.modeling.prediction import load_model, save_model
from nyc311.modeling.selection import ModelSelector
from tests.test_data_time import panel_fixture


ORACLE = json.loads((Path(__file__).parent / 'fixtures/relative_residual_expected.json').read_text())


@pytest.fixture
def relative_config():
    cfg = Config(**ORACLE['config'])
    cfg.catboost_relative_residual = True
    return cfg.validate()


def test_relative_candidate_matches_frozen_experiment_and_survives_reload(relative_config, tmp_path, monkeypatch):
    cfg = relative_config
    panel = panel_fixture(cfg, ORACLE['training_days'])
    model = GlobalCountModel(cfg).fit(panel)
    expected = ORACLE['predictions']
    np.testing.assert_allclose(model.predict(panel, ORACLE['target'], ORACLE['through']), expected, rtol=1e-10)
    monkeypatch.setenv('MODEL_ARTIFACT_DIR', str(tmp_path))
    metadata = {'config_hash': cfg.hash, 'artifact': save_model(model, 'relative-oracle', cfg)}
    restored = load_model(metadata, cfg)
    np.testing.assert_allclose(restored.predict(panel, ORACLE['target'], ORACLE['through']), expected, rtol=1e-10)
    old_cfg = Config(**ORACLE['config']).validate()
    with pytest.raises(ModelingError, match='config'):
        load_model(metadata, old_cfg)


def test_relative_feature_scale_has_floor_and_keeps_calendar(relative_config):
    model = GlobalCountModel(relative_config)
    frame = model.fe.for_date(panel_fixture(relative_config, 45), ORACLE['target'], ORACLE['through'])
    frame['same_weekday_mean'] = [0., 100.]
    frame['lag_7'] = [10., 250.]
    matrix = model.matrix(frame)
    np.testing.assert_allclose(matrix.lag_7, [.5, 2.5])
    np.testing.assert_allclose(matrix.same_weekday_mean, [0., 1.])
    np.testing.assert_allclose(matrix.log_series_level, np.log1p([20., 100.]), rtol=1e-6)
    np.testing.assert_array_equal(matrix.dow, frame.dow)


def test_relative_transform_cannot_reuse_absolute_artifact_hash(relative_config):
    legacy = Config(**ORACLE['config'])
    assert legacy.hash == ORACLE['legacy_config_hash']
    assert relative_config.hash != legacy.hash


@pytest.mark.parametrize('changes', [
    {'catboost_relative_residual': 'yes'}, {'catboost_relative_residual': 1},
    {'catboost_loss': 'Poisson'}, {'catboost_offset': False},
    {'catboost_feature_set': 'legacy'}, {'catboost_feature_set': 'stationary'},
    {'feature_schema_version': 'nyc311-features-v2'},
])
def test_relative_transform_rejects_incompatible_configuration(relative_config, changes):
    for key, value in changes.items():
        setattr(relative_config, key, value)
    with pytest.raises(ConfigError, match='relative'):
        relative_config.validate()


def test_relative_zero_panel_stays_zero(relative_config):
    panel = panel_fixture(relative_config, 45)
    panel['request_count'] = 0.
    model = GlobalCountModel(relative_config).fit(panel)
    np.testing.assert_array_equal(model.predict(panel, ORACLE['target'], ORACLE['through']), [0., 0.])


@pytest.mark.parametrize('candidate_mae, winner', [(38.54081632653061, 'weekday_mean4'), (38., 'catboost_mae')])
def test_relative_candidate_still_must_clear_two_percent_gate(relative_config, candidate_mae, winner):
    reports = [{'candidate': name, 'status': 'ok', 'metrics': {'mae': value}} for name, value in [
        ('seasonal_naive', 46.), ('weekday_mean4', 39.01587301587302), ('catboost_mae', candidate_mae)]]
    result = ModelSelector(relative_config).select(reports)
    assert result['selected_model'] == winner
    assert result['holdout_used_for_selection'] is False
