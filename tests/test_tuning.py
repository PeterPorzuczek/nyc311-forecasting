from dataclasses import asdict
import pickle

from catboost import CatBoostRegressor, Pool
import numpy as np
import pandas as pd
import pytest

from nyc311.modeling.count_model import GlobalCountModel
from nyc311.modeling.tuning import score_frame
from nyc311.modeling.validation import candidate_names, make_model, validate_candidate
from nyc311.core.common import ModelingError, digest
from tests.test_data_time import panel_fixture
from nyc311.preparation.feature_engineer import CATEGORICAL, FeatureEngineer


def test_legacy_config_hash_unchanged(config):
    original = asdict(config)
    for key in ["catboost_loss", "catboost_feature_set", "catboost_offset", "catboost_relative_residual", "holiday_calendar"]:
        del original[key]
    assert config.hash == digest(original)


def test_new_weekday_features_are_causal_and_deseasonalized(config):
    config.feature_schema_version = "nyc311-features-v3"
    panel = panel_fixture(config, 70)
    panel.request_count = 100 * (pd.to_datetime(panel.date).dt.dayofweek + 1)
    fe = FeatureEngineer(config)
    features = fe.for_date(panel, "2026-10-05", "2026-10-02")
    assert np.allclose(features.weekday_adjusted_ratio_7, 1)
    assert np.allclose(features.weekday_adjusted_ratio_14, 1)
    assert np.allclose(features.same_weekday_median4, 100)
    corrupted = panel.copy()
    corrupted.loc[corrupted.date > "2026-10-02", "request_count"] = 999999
    pd.testing.assert_frame_equal(features, fe.for_date(corrupted, "2026-10-05", "2026-10-02"))
    assert all(fe.matrix(features)[c].dtype == object for c in CATEGORICAL)


@pytest.mark.parametrize("loss", ["Poisson", "MAE"])
def test_offset_link_matches_pool_inference_and_serialization(config, loss):
    config.feature_schema_version = "nyc311-features-v3"
    config.catboost_feature_set = "seasonal"
    config.catboost_offset = True
    config.catboost_loss = loss
    panel = panel_fixture(config, 45)
    model = GlobalCountModel(config).fit(panel)
    frame = model.fe.for_date(panel, "2026-09-18", panel.date.max())
    pool = Pool(model.matrix(frame), cat_features=CATEGORICAL, baseline=model.offset(frame))
    combined = model.model.predict(pool, prediction_type="RawFormulaVal")
    expected = np.exp(combined) if loss == "Poisson" else np.maximum(combined, 0)
    np.testing.assert_allclose(model.predict_frame(frame), expected, rtol=2e-6)
    assert not set(["month", "year_sin", "year_cos", "history_days"]) & set(model.columns)
    np.testing.assert_allclose(model.predict_frame(frame), pickle.loads(pickle.dumps(model)).predict_frame(frame))


def test_cached_weekly_scoring_matches_live_cutoffs(config):
    panel = panel_fixture(config, 35)
    dates = sorted(panel.date.unique())[-4:]
    config.refit_days = 2
    frame = FeatureEngineer(config).training_frame(panel)
    cached = score_frame(frame, config, dates, development_end=dates[-1])
    live = validate_candidate("catboost_poisson", panel, config, dates)
    assert cached["metrics"] == live["metrics"]
    np.testing.assert_allclose([x["expected_count"] for x in cached["records"]], [x["expected_count"] for x in live["records"]])
    assert all(x["cutoff"] < x["first_target"] for x in cached["refits"])


def test_development_scoring_refuses_holdout_rows(config):
    panel = panel_fixture(config, 35)
    frame = FeatureEngineer(config).training_frame(panel)
    with pytest.raises(ModelingError, match="Holdout rows"):
        score_frame(frame, config, ["2026-08-25"], development_end="2026-08-30")


def test_auxiliary_importance_respects_cpu_budget(config, monkeypatch):
    seen = []
    original = CatBoostRegressor.get_feature_importance

    def capture(self, *args, **kwargs):
        seen.append(kwargs.get("thread_count"))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(CatBoostRegressor, "get_feature_importance", capture)
    GlobalCountModel(config).fit(panel_fixture(config, 20))
    assert seen and all(n == config.cpu_threads for n in seen)


def test_candidate_name_matches_training_objective(config):
    config.catboost_loss = "MAE"
    assert candidate_names(config)[-1] == "catboost_mae"
    assert isinstance(make_model("catboost_mae", config), GlobalCountModel)
    with pytest.raises(ModelingError):
        make_model("catboost_poisson", config)
