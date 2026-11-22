"""Nested rolling-origin forecast errors, not full-fit in-sample residuals."""
from datetime import timedelta

import numpy as np
import pandas as pd
from xgboost import XGBRegressor

from models.count_model import xgb_parameters
from models.multivariate import MultivariateEngine
from pipeline.common import ModelingError, day
from transform.feature_engineer import FeatureEngineer


class MLHybridCorrector:
    def __init__(self, config):
        self.cfg = config
        self.fe = FeatureEngineer(config)
        self.provenance = []
        self.failures = []

    def fit(self, panel):
        date_values = sorted(panel.date.unique())
        matrices, residuals = [], []
        base = None
        last_refit = None
        for target in date_values[-self.cfg.inner_oof_days:]:
            cutoff = day(target) - timedelta(days=self.cfg.maturity_days + 1)
            train = panel[panel.date <= cutoff.isoformat()]
            if train.date.nunique() < self.cfg.min_train_days:
                continue
            if base is None or (day(target) - last_refit).days >= self.cfg.refit_days:
                base = MultivariateEngine(self.cfg).fit(train)
                last_refit = day(target)
            pred = base.predict(train, target, cutoff.isoformat())
            features = self.fe.for_date(train, target, cutoff)
            truth = panel[panel.date == target].set_index(["borough", "complaint_type_group"])
            y = np.asarray([truth.loc[g, "request_count"] for g in self.cfg.groups], dtype=float)
            if not np.isfinite(y).all():
                continue
            matrix = self.fe.matrix(features)
            matrix["base_prediction"] = pred
            matrices.append(matrix)
            residuals.extend(y - pred)
            self.provenance.append({"target_date": target, "training_through": base.trained_through,
                                    "available_through": cutoff.isoformat(), "error_kind": "out_of_fold_forecast"})
        if not matrices:
            raise ModelingError("Insufficient inner OOF errors for hybrid")
        matrix = pd.concat(matrices, ignore_index=True)
        if len(matrix) != len(residuals):
            raise ModelingError("OOF feature/residual alignment mismatch")
        self.columns = list(matrix.columns)
        self.corrector = XGBRegressor(objective="reg:squarederror", **xgb_parameters(self.cfg))
        self.corrector.fit(matrix, np.asarray(residuals, dtype=float))
        self.base = MultivariateEngine(self.cfg).fit(panel)
        self.failures = self.base.failures
        return self

    def predict(self, panel, target_date, through):
        pred = self.base.predict(panel, target_date, through)
        matrix = self.fe.matrix(self.fe.for_date(panel, target_date, through))
        matrix["base_prediction"] = pred
        correction = self.corrector.predict(matrix[self.columns])
        result = pred + correction
        if not np.isfinite(result).all():
            raise ModelingError("Nonfinite hybrid output")
        self.clipped = int((result < 0).sum())
        return np.maximum(result, 0)
