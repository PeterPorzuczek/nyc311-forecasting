"""One shared, categorical CatBoost Poisson model for the complete panel."""
import numpy as np
from catboost import CatBoostRegressor

from pipeline.common import ModelingError
from transform.feature_engineer import FeatureEngineer, GROUP


class GlobalCountModel:
    def __init__(self, config):
        self.cfg = config
        self.fe = FeatureEngineer(config)
        self.failures = []

    def fit(self, panel):
        frame = self.fe.training_frame(panel)
        frame = frame[(frame.history_days >= self.cfg.min_feature_history_days) & frame.request_count.notna()]
        frame = frame.sort_values(["date", *GROUP]).reset_index(drop=True)
        if frame.empty:
            raise ModelingError("Insufficient count-model training labels")
        self.training_rows = len(frame)
        self.columns = list(self.fe.matrix(frame).columns)
        self.all_zero = bool((frame.request_count == 0).all())
        if not self.all_zero:
            self.model = CatBoostRegressor(
                loss_function="Poisson", iterations=self.cfg.catboost_iterations,
                depth=self.cfg.catboost_depth, learning_rate=self.cfg.catboost_learning_rate,
                l2_leaf_reg=self.cfg.catboost_l2_leaf_reg, thread_count=self.cfg.cpu_threads,
                random_seed=self.cfg.seed, task_type="CPU", has_time=True,
                allow_writing_files=False, verbose=False, allow_const_label=True)
            self.model.fit(self.fe.matrix(frame), frame.request_count.to_numpy(dtype=float), cat_features=GROUP)
            self.feature_importance = dict(zip(self.columns, self.model.feature_importances_.tolist(), strict=True))
        else:
            self.feature_importance = {}
        return self

    def predict(self, panel, target_date, through):
        if self.all_zero:
            return np.zeros(len(self.cfg.groups))
        matrix = self.fe.matrix(self.fe.for_date(panel, target_date, through))[self.columns]
        # The Poisson raw margin is log(mean); request the mean exactly once.
        result = np.asarray(self.model.predict(matrix, prediction_type="Exponent", thread_count=self.cfg.cpu_threads), dtype=float)
        if not np.isfinite(result).all() or (result < 0).any():
            raise ModelingError("Invalid Poisson output scale")
        return result
