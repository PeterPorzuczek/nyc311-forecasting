"""One shared, categorical CatBoost Poisson model for the complete panel."""
import numpy as np
from catboost import CatBoostRegressor, Pool

from pipeline.common import ModelingError
from transform.feature_engineer import FeatureEngineer, CATEGORICAL, GROUP


class CPUCountRegressor(CatBoostRegressor):
    """CatBoost's automatic post-fit importance otherwise defaults to all CPUs."""

    def get_feature_importance(self, *args, **kwargs):
        kwargs.setdefault("thread_count", self.get_param("thread_count"))
        return super().get_feature_importance(*args, **kwargs)


class GlobalCountModel:
    def __init__(self, config):
        self.cfg = config
        self.fe = FeatureEngineer(config)
        self.failures = []

    def fit(self, panel):
        return self.fit_frame(self.fe.training_frame(panel))

    def matrix(self, frame):
        matrix = self.fe.matrix(frame)
        if self.cfg.catboost_feature_set != "legacy":
            matrix = matrix.drop(columns=["month", "year_sin", "year_cos", "history_days"])
        return matrix

    def offset(self, frame):
        if not self.cfg.catboost_offset:
            return np.zeros(len(frame))
        level = frame.same_weekday_mean.to_numpy(dtype=float)
        if not np.isfinite(level).all():
            raise ModelingError("Count offset requires available weekday history")
        return np.log(np.maximum(level, .1)) if self.cfg.catboost_loss == "Poisson" else level

    def fit_frame(self, frame):
        frame = frame[(frame.history_days >= self.cfg.min_feature_history_days) & frame.request_count.notna()]
        frame = frame.sort_values(["date", *GROUP]).reset_index(drop=True)
        if frame.empty:
            raise ModelingError("Insufficient count-model training labels")
        self.training_rows = len(frame)
        self.columns = list(self.matrix(frame).columns)
        self.all_zero = bool((frame.request_count == 0).all())
        if not self.all_zero:
            self.model = CPUCountRegressor(
                loss_function=self.cfg.catboost_loss, iterations=self.cfg.catboost_iterations,
                depth=self.cfg.catboost_depth, learning_rate=self.cfg.catboost_learning_rate,
                l2_leaf_reg=self.cfg.catboost_l2_leaf_reg, thread_count=self.cfg.cpu_threads,
                random_seed=self.cfg.seed, task_type="CPU", has_time=True,
                allow_writing_files=False, verbose=False, allow_const_label=True,
                **({"boost_from_average": False} if self.cfg.catboost_offset else {}))
            pool = Pool(self.matrix(frame), frame.request_count.to_numpy(dtype=float),
                        cat_features=[c for c in CATEGORICAL if c in self.columns],
                        baseline=self.offset(frame) if self.cfg.catboost_offset else None,
                        thread_count=self.cfg.cpu_threads)
            self.model.fit(pool)
            self.feature_importance = dict(zip(self.columns, self.model.feature_importances_.tolist(), strict=True))
        else:
            self.feature_importance = {}
        return self

    def predict(self, panel, target_date, through):
        return self.predict_frame(self.fe.for_date(panel, target_date, through))

    def predict_frame(self, frame):
        if self.all_zero:
            return np.zeros(len(frame))
        matrix = self.matrix(frame)[self.columns]
        margin = np.asarray(self.model.predict(matrix, prediction_type="RawFormulaVal", thread_count=self.cfg.cpu_threads), dtype=float)
        # Pool baselines initialize training, but are supplied explicitly again
        # at inference. Apply the link once, to the complete formula.
        margin += self.offset(frame)
        result = np.exp(margin) if self.cfg.catboost_loss == "Poisson" else np.maximum(margin, 0)
        if not np.isfinite(result).all() or (result < 0).any():
            raise ModelingError("Invalid Poisson output scale")
        return result
