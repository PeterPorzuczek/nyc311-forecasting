import numpy as np
from catboost import CatBoostRegressor, Pool

from nyc311.core.common import ModelingError
from nyc311.preparation.feature_engineer import FeatureEngineer, CATEGORICAL, GROUP


class CPUCountRegressor(CatBoostRegressor):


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

    @property
    def target_transform(self):
        return "weekday_relative_residual" if self.cfg.catboost_relative_residual else "identity"

    @staticmethod
    def relative_scale(frame):
        level = frame.same_weekday_mean.to_numpy(dtype=float)
        if not np.isfinite(level).all() or (level < 0).any():
            raise ModelingError("Relative residual requires finite nonnegative weekday history")
        return np.maximum(level, 20.)

    def matrix(self, frame):
        matrix = self.fe.matrix(frame)
        if self.cfg.catboost_feature_set != "legacy":
            matrix = matrix.drop(columns=["month", "year_sin", "year_cos", "history_days"])
        if self.cfg.catboost_relative_residual:
            scale = self.relative_scale(frame)
            count_columns = [c for c in matrix if c.startswith(("lag_", "cutoff_lag_", "rolling_mean_", "rolling_std_"))]
            count_columns += ["weekly_trend", "same_weekday_mean", "last_available_count", "same_weekday_median4",
                              "same_weekday_mean8", "same_weekday_std4"]
            matrix[count_columns] = matrix[count_columns].div(scale, axis=0).astype("float32")
            matrix["log_series_level"] = np.log1p(scale).astype("float32")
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
            target = frame.request_count.to_numpy(dtype=float)
            baseline = self.offset(frame) if self.cfg.catboost_offset else None
            weights = None
            if self.cfg.catboost_relative_residual:
                scale = self.relative_scale(frame)
                target = (target - baseline) / scale
                # Weighted residual MAE equals count MAE up to a constant.
                weights = scale / scale.mean()
                baseline = None
            self.model = CPUCountRegressor(
                loss_function=self.cfg.catboost_loss, iterations=self.cfg.catboost_iterations,
                depth=self.cfg.catboost_depth, learning_rate=self.cfg.catboost_learning_rate,
                l2_leaf_reg=self.cfg.catboost_l2_leaf_reg, thread_count=self.cfg.cpu_threads,
                random_seed=self.cfg.seed, task_type="CPU", has_time=True,
                allow_writing_files=False, verbose=False, allow_const_label=True,
                **({"boost_from_average": False} if self.cfg.catboost_offset else {}))
            pool = Pool(self.matrix(frame), target,
                        cat_features=[c for c in CATEGORICAL if c in self.columns],
                        baseline=baseline, weight=weights,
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


        if self.cfg.catboost_relative_residual:
            result = np.maximum(self.offset(frame) + margin * self.relative_scale(frame), 0)
        else:
            margin += self.offset(frame)
            result = np.exp(margin) if self.cfg.catboost_loss == "Poisson" else np.maximum(margin, 0)
        if not np.isfinite(result).all() or (result < 0).any():
            raise ModelingError("Invalid count-model output scale")
        return result
