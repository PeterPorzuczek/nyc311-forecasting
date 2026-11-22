import pickle

import numpy as np
import pandas as pd
import pytest

from analytics.diagnostics import metrics
from models.baselines import SeasonalBaseline
from models.count_model import GlobalCountModel
from models.output import integer_counts
from models.selection import ModelSelector
from models.validation import candidate_names, date_folds, validate_candidate
from pipeline.common import ModelingError
from tests.test_data_time import panel_fixture
from transform.feature_engineer import FeatureEngineer, GROUP, calendar


def test_whole_date_folds_and_holdout(config):
    panel = panel_fixture(config)
    folds, holdout = date_folds(panel, config)
    chosen = [d for fold in folds for d in fold]
    assert max(chosen) < min(holdout)
    assert len(chosen) == config.folds * config.fold_days
    assert all(len(panel[panel.date == d]) == len(config.groups) for d in chosen + holdout)
    assert candidate_names(config) == ("seasonal_naive", "weekday_mean4", "catboost_poisson")


def test_poisson_mean_scale_categories_roundtrip_determinism(config):
    config.catboost_iterations = 100
    panel = panel_fixture(config, 40)
    model = GlobalCountModel(config).fit(panel)
    target, through = "2026-09-12", panel.date.max()
    result = model.predict(panel, target, through)
    matrix = FeatureEngineer(config).matrix(FeatureEngineer(config).for_date(panel, target, through))
    assert all(matrix[g].dtype == object for g in GROUP)
    assert model.model.get_params()["loss_function"] == "Poisson"
    assert model.model.get_params()["has_time"] is True
    margin = model.model.predict(matrix, prediction_type="RawFormulaVal")
    np.testing.assert_allclose(result, np.exp(margin), rtol=1e-10)
    assert np.all(result < 1000) and np.all(result > 1)
    np.testing.assert_allclose(result, pickle.loads(pickle.dumps(model)).predict(panel, target, through))
    np.testing.assert_allclose(result, GlobalCountModel(config).fit(panel).predict(panel, target, through))
    # Native categorical handling also supports labels absent during fitting.
    matrix.loc[0, "borough"] = "NEW_AREA"
    assert np.isfinite(model.model.predict(matrix, prediction_type="Exponent")).all()


def test_zero_short_history(config):
    panel = panel_fixture(config, 15)
    panel.request_count = 0.0
    assert np.all(GlobalCountModel(config).fit(panel).predict(panel, "2026-08-18", "2026-08-15") == 0)
    with pytest.raises(ModelingError, match="Insufficient"):
        GlobalCountModel(config).fit(panel[panel.date == "2026-08-01"])
    with pytest.raises(ModelingError):
        SeasonalBaseline(config).predict(panel[panel.date == "2026-08-01"], "2026-08-03", "2026-08-01")


def test_integer_output_and_invalid_predictions():
    assert integer_counts([0, .49, .5, 1.5, 23.5, 24.49]).tolist() == [0, 0, 1, 2, 24, 24]
    for values in [[-1], [np.nan], [np.inf], [2**63]]:
        with pytest.raises(ModelingError):
            integer_counts(values)


def test_deterministic_selection_threshold_and_metrics(config):
    results = [{"candidate": name, "status": "ok", "metrics": {"mae": mae}} for name, mae in
               [("seasonal_naive", 10.0), ("weekday_mean4", 10.0), ("catboost_poisson", 9.9)]]
    selected = ModelSelector(config).select(results)
    assert selected["selected_model"] == "seasonal_naive"
    assert selected["selection_reason"] == "catboost_gain_below_threshold"
    assert ModelSelector(config).select(list(reversed(results))) == selected
    assert metrics([0, 0], [0, 1])["wape"] is None
    assert metrics([], [])["reason"] == "no_mature_labels"
    assert metrics([2, 4], [3, 3])["mae"] == 1


def test_validation_scores_published_integer_counts(config):
    panel = panel_fixture(config, 35)
    panel.loc[panel.complaint_type_group == "OTHER", "request_count"] = 0
    dates = sorted(panel.date.unique())[-3:]
    result = validate_candidate("catboost_poisson", panel, config, dates)
    assert result["metrics"]["n"] == 3 * len(config.groups)
    assert all(isinstance(r["y_pred"], int) for r in result["records"])
    assert all(r["y_pred"] == integer_counts([r["expected_count"]])[0] for r in result["records"])
    assert result["metrics"] == metrics([r["y_true"] for r in result["records"]], [r["y_pred"] for r in result["records"]])


def test_cutoff_windows_calendar_and_training_no_future(config):
    panel = panel_fixture(config, 45)
    fe = FeatureEngineer(config)
    target, through = "2026-09-10", "2026-09-07"
    features = fe.for_date(panel, target, through)
    group = panel[(panel.borough == config.groups[0][0]) & (panel.complaint_type_group == config.groups[0][1])]
    actual = group[(group.date >= "2026-09-01") & (group.date <= through)].request_count
    assert features.iloc[0].rolling_mean_7 == actual.mean()
    assert features.iloc[0].available_7 == 7
    assert features.iloc[0].cutoff_lag_0 == actual.iloc[-1]
    corrupted = panel.copy()
    corrupted.loc[corrupted.date > through, "request_count"] = 999999
    pd.testing.assert_frame_equal(features, fe.for_date(corrupted, target, through))
    assert calendar("2026-07-03")["federal_holiday"] == 1  # observed Independence Day
    assert calendar("2026-07-02")["before_holiday"] == 1


def test_large_constant_counts_remain_stable_with_one_extra_day_of_latency(config):
    config.catboost_iterations = 400
    config.catboost_depth = 6
    panel = panel_fixture(config, 60)
    panel.loc[panel.complaint_type_group == "Noise - Residential", "request_count"] = 100
    panel.loc[panel.complaint_type_group == "OTHER", "request_count"] = 3000
    model = GlobalCountModel(config).fit(panel)
    for target in ["2026-10-02", "2026-10-03"]:
        np.testing.assert_allclose(model.predict(panel, target, panel.date.max()), [100, 3000], rtol=.05)
