import pickle

import numpy as np
import pandas as pd
import pytest

from analytics.diagnostics import QuantDiagnostics, metrics
from models.baselines import SeasonalBaseline
from models.count_model import GlobalCountModel
from models.ml_hybrid import MLHybridCorrector
from models.multivariate import MultivariateEngine
from models.multivariate_adjusted import MultivariateAdjustedEngine
from models.validation import date_folds, validate_candidate
from pipeline.common import ModelingError, day
from tests.test_data_time import panel_fixture
from transform.feature_engineer import FeatureEngineer


def test_whole_date_folds_and_holdout(config):
    panel = panel_fixture(config)
    folds, holdout = date_folds(panel, config)
    chosen = [d for fold in folds for d in fold]
    assert max(chosen) < min(holdout)
    assert len(chosen) == config.folds * config.fold_days
    assert all(len(panel[panel.date == d]) == len(config.groups) for d in chosen + holdout)


def test_differenced_model_predicts_levels_across_gap(config):
    config.arima_order = [0, 1, 0]
    config.arima_maxiter = 400
    panel = panel_fixture(config, 60)
    rng = np.random.default_rng(12)
    for group in config.groups:
        mask = (panel.borough == group[0]) & (panel.complaint_type_group == group[1])
        panel.loc[mask, "request_count"] = 100 + rng.normal(0, 2, mask.sum()).cumsum()
    model = MultivariateEngine(config).fit(panel)
    assert all(m is not None for m in model.models.values()), model.failures
    assert all(not m.model.simple_differencing for m in model.models.values())
    through = panel.date.max()
    target = (day(through) + pd.Timedelta(days=3)).isoformat()
    pred = model.predict(panel, target, through)
    assert np.all(pred > 50) and np.isfinite(pred).all()
    np.testing.assert_allclose(pred, pickle.loads(pickle.dumps(model)).predict(panel, target, through))


def test_hybrid_only_inner_oof_errors(config):
    panel = panel_fixture(config, 32)
    train = panel[panel.date < "2026-08-30"]
    model = MLHybridCorrector(config).fit(train)
    assert len(model.provenance) == config.inner_oof_days
    assert all(p["training_through"] <= p["available_through"] < p["target_date"] < "2026-08-30" for p in model.provenance)
    assert model.corrector.get_xgb_params()["objective"] == "reg:squarederror"
    pred = model.predict(train, "2026-08-31", "2026-08-29")
    assert np.isfinite(pred).all() and (pred >= 0).all()


def test_poisson_predict_is_mean_not_log_or_exp(config):
    panel = panel_fixture(config, 32)
    model = GlobalCountModel(config).fit(panel)
    target, through = "2026-09-04", panel.date.max()
    result = model.predict(panel, target, through)
    matrix = FeatureEngineer(config).matrix(FeatureEngineer(config).for_date(panel, target, through))
    margin = model.model.predict(matrix, output_margin=True)
    np.testing.assert_allclose(result, np.exp(margin), rtol=1e-5)
    assert np.all(result < 1000)
    np.testing.assert_allclose(result, pickle.loads(pickle.dumps(model)).predict(panel, target, through))
    np.testing.assert_allclose(result, GlobalCountModel(config).fit(panel).predict(panel, target, through))


def test_zero_short_and_nonconverged_series(config, monkeypatch):
    panel = panel_fixture(config, 15)
    panel.request_count = 0.0
    model = MultivariateEngine(config).fit(panel)
    assert len(model.failures) == len(config.groups)
    assert np.all(model.predict(panel, "2026-08-18", "2026-08-15") == 0)
    assert np.all(GlobalCountModel(config).fit(panel).predict(panel, "2026-08-18", "2026-08-15") == 0)
    assert QuantDiagnostics.run_stationarity_tests(panel.request_count)["adf_p"] is None
    with pytest.raises(ModelingError):
        SeasonalBaseline(config).predict(panel[panel.date == "2026-08-01"], "2026-08-03", "2026-08-01")
    from unittest.mock import Mock
    failure = Mock()
    failure.fit.return_value.mle_retvals = {"converged": False}
    monkeypatch.setattr("models.multivariate.SARIMAX", Mock(return_value=failure))
    nonconverged = MultivariateEngine(config).fit(panel_fixture(config, 15))
    assert all(f["reason"] == "non_converged_or_nonfinite_parameters" for f in nonconverged.failures)


def test_deterministic_selection_threshold_and_metrics(config):
    results = [{"candidate": name, "status": "ok", "metrics": {"mae": mae}} for name, mae in
               [("seasonal_naive", 10.0), ("weekday_mean4", 10.0), ("hybrid", 9.9)]]
    selected = MultivariateAdjustedEngine(config).select(results)
    assert selected["selected_model"] == "seasonal_naive"
    assert selected["selection_reason"] == "complex_model_gain_below_threshold"
    assert MultivariateAdjustedEngine(config).select(list(reversed(results))) == selected
    assert metrics([0, 0], [0, 1])["wape"] is None
    assert metrics([], [])["reason"] == "no_mature_labels"
    assert metrics([2, 4], [3, 3])["mae"] == 1


def test_validation_all_groups_including_fallback(config):
    panel = panel_fixture(config, 35)
    panel.loc[panel.complaint_type_group == "OTHER", "request_count"] = 0
    dates = sorted(panel.date.unique())[-3:]
    result = validate_candidate("arimax", panel, config, dates)
    assert result["metrics"]["n"] == 3 * len(config.groups)
    assert result["failures"]
    assert {r["date"] for r in result["records"]} == set(dates)
