import numpy as np
from xgboost import XGBRegressor

from pipeline.common import ModelingError
from transform.feature_engineer import FeatureEngineer


def xgb_parameters(config):
    return dict(n_estimators=config.xgb_estimators, max_depth=config.xgb_depth,
                learning_rate=0.05, subsample=1.0, colsample_bytree=1.0,
                tree_method="hist", device="cpu", n_jobs=config.cpu_threads,
                random_state=config.seed)


class GlobalCountModel:
    def __init__(self, config):
        self.cfg = config
        self.fe = FeatureEngineer(config)
        self.failures = []

    def fit(self, panel):
        frame = self.fe.training_frame(panel)
        frame = frame[(frame.history_days >= 7) & frame.request_count.notna()]
        if frame.empty:
            raise ModelingError("Insufficient count-model training labels")
        self.columns = list(self.fe.matrix(frame).columns)
        self.all_zero = bool((frame.request_count == 0).all())
        if not self.all_zero:
            # Explicit mean-scale intercept avoids the 2.1.3 automatic Poisson
            # intercept pathology; fitted only on this fold's training labels.
            self.model = XGBRegressor(objective="count:poisson", base_score=max(float(frame.request_count.mean()), 1e-6),
                                      **xgb_parameters(self.cfg))
            self.model.fit(self.fe.matrix(frame), frame.request_count.to_numpy(dtype=float))
        return self

    def predict(self, panel, target_date, through):
        if self.all_zero:
            return np.zeros(len(self.cfg.groups))
        matrix = self.fe.matrix(self.fe.for_date(panel, target_date, through))[self.columns]
        # sklearn predict returns the inverse-link mean; do NOT exponentiate it.
        result = self.model.predict(matrix).astype(float)
        if not np.isfinite(result).all() or (result < 0).any():
            raise ModelingError("Invalid Poisson output scale")
        return result
