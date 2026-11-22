"""Daily ARIMAX/SARIMAX per series. All predictions are levels, never differences."""
import warnings

import numpy as np
import pandas as pd
from statsmodels.tsa.statespace.sarimax import SARIMAX

from models.baselines import SeasonalBaseline
from pipeline.common import ModelingError, day
from transform.feature_engineer import calendar


def exog(dates):
    return np.asarray([[calendar(d)[k] for k in ("weekend", "dow_sin", "dow_cos")] for d in dates], dtype=float)


class MultivariateEngine:
    def __init__(self, config, seasonal=False):
        self.cfg, self.seasonal = config, seasonal
        self.models, self.failures = {}, []

    def fit(self, panel):
        self.trained_through = panel.date.max()
        for area, cat in self.cfg.groups:
            series = panel[(panel.borough == area) & (panel.complaint_type_group == cat)].sort_values("date")
            y = series.request_count.to_numpy(dtype=float)
            try:
                if len(y) < self.cfg.min_train_days or not np.isfinite(y).all() or np.ptp(y) == 0:
                    raise ModelingError("short_missing_or_constant_series")
                if len(pd.date_range(series.date.min(), series.date.max())) != len(y):
                    raise ModelingError("non_contiguous_series")
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    model = SARIMAX(y, exog=exog(series.date), order=tuple(self.cfg.arima_order),
                                    seasonal_order=(1, 0, 0, 7) if self.seasonal else (0, 0, 0, 0),
                                    simple_differencing=False, enforce_stationarity=False,
                                    enforce_invertibility=False).fit(disp=False, method="lbfgs", maxiter=self.cfg.arima_maxiter, low_memory=False)
                if not model.mle_retvals.get("converged", False) or not np.isfinite(model.params).all():
                    raise ModelingError("non_converged_or_nonfinite_parameters")
                if len(model.resid) != len(y) or not np.isfinite(model.resid).all():
                    raise ModelingError("invalid_residual_alignment")
                self.models[(area, cat)] = model
            except (ValueError, np.linalg.LinAlgError, ModelingError) as exc:
                self.models[(area, cat)] = None
                self.failures.append({"borough": area, "category": cat, "reason": str(exc), "fallback": "seasonal_naive"})
        return self

    def predict(self, panel, target_date, through):
        baseline = SeasonalBaseline(self.cfg).predict(panel, target_date, through)
        outputs = []
        self.clipped = 0
        for i, group in enumerate(self.cfg.groups):
            model = self.models.get(group)
            if model is None:
                outputs.append(baseline[i])
                continue
            new = panel[(panel.borough == group[0]) & (panel.complaint_type_group == group[1]) &
                        (panel.date > self.trained_through) & (panel.date <= str(through))].sort_values("date")
            conditioned = model
            if len(new):
                conditioned = model.append(new.request_count.to_numpy(dtype=float), exog=exog(new.date), refit=False)
            future = pd.date_range(day(through) + pd.Timedelta(days=1), day(target_date), freq="D")
            if not len(future):
                raise ModelingError("Future target must follow data cutoff")
            value = float(np.asarray(conditioned.get_forecast(steps=len(future), exog=exog(future)).predicted_mean)[-1])
            if not np.isfinite(value):
                raise ModelingError("Nonfinite econometric prediction")
            self.clipped += int(value < 0)
            outputs.append(max(0.0, value))
        return np.asarray(outputs)
