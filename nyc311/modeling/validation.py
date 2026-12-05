from datetime import timedelta
import time

import numpy as np

from nyc311.modeling.diagnostics import metrics
from nyc311.modeling.baselines import RollingMeanBaseline, SeasonalBaseline
from nyc311.modeling.count_model import GlobalCountModel
from nyc311.modeling.output import ROUNDING_POLICY, integer_counts
from nyc311.core.common import ModelingError, day

CANDIDATES = ("seasonal_naive", "weekday_mean4", "catboost_poisson", "catboost_mae", "rolling_mean28")


def baseline_names(config):
    extra = tuple(getattr(config, "extra_baselines", ()))
    if extra not in ((), ("rolling_mean28",)):
        raise ModelingError("Unsupported extra baseline configuration")
    return (*CANDIDATES[:2], *extra)


def candidate_names(config):
    return (*baseline_names(config), "catboost_" + config.catboost_loss.lower())


def make_model(name, config):
    if name not in candidate_names(config):
        raise ModelingError("Unknown or disabled candidate")
    if name == "rolling_mean28":
        return RollingMeanBaseline(config)
    if name in CANDIDATES[:2]:
        return SeasonalBaseline(config, 1 if name == "seasonal_naive" else 4)
    if name in CANDIDATES[2:] and name == candidate_names(config)[-1]:
        return GlobalCountModel(config)
    raise ModelingError("Unknown candidate")


def date_folds(panel, config):
    values = sorted(panel.date.unique())
    needed = config.folds * config.fold_days + config.holdout_days
    if len(values) < needed + config.min_train_days + config.maturity_days:
        return [], []
    selection = values[-needed:-config.holdout_days]
    folds = [selection[i:i + config.fold_days] for i in range(0, len(selection), config.fold_days)]
    return folds, values[-config.holdout_days:]


def validate_candidate(name, panel, config, evaluation_dates):
    started = time.monotonic()
    records, failures = [], []
    model, last_refit = None, None
    clipped = 0
    for target in evaluation_dates:
        through = (day(target) - timedelta(days=config.maturity_days + 1)).isoformat()
        training = panel[panel.date <= through]
        if model is None or (day(target) - last_refit).days >= config.refit_days:
            model = make_model(name, config).fit(training)
            last_refit = day(target)
            failures.extend(getattr(model, "failures", []))
        expected = model.predict(training, target, through)
        predictions = integer_counts(expected)
        clipped += getattr(model, "clipped", 0)
        truth = panel[panel.date == target].set_index(["borough", "complaint_type_group"])
        for (area, cat), pred, mean in zip(config.groups, predictions, expected, strict=True):
            actual = float(truth.loc[(area, cat), "request_count"])
            if not np.isfinite(actual) or not np.isfinite(pred) or pred < 0:
                raise ModelingError("Validation cannot omit a required group or invalid prediction")
            records.append({"date": target, "borough": area, "complaint_type_group": cat,
                            "y_true": actual, "y_pred": int(pred), "expected_count": float(mean)})
    result = metrics([r["y_true"] for r in records], [r["y_pred"] for r in records])
    breakdown = {}
    for field in ("borough", "complaint_type_group"):
        breakdown[field] = {}
        for label in sorted({r[field] for r in records}):
            group = [r for r in records if r[field] == label]
            breakdown[field][label] = metrics([r["y_true"] for r in group], [r["y_pred"] for r in group])
    return {"candidate": name, "status": "ok", "metrics": result, "rounding_policy": ROUNDING_POLICY,
            "target_transform": getattr(model, "target_transform", None),
            "expected_count_metrics": metrics([r["y_true"] for r in records], [r["expected_count"] for r in records]), "breakdown": breakdown,
            "days": len(evaluation_dates), "failures": failures,
            "clipped_predictions": clipped, "duration_seconds": time.monotonic() - started,
            "cpu_threads": config.cpu_threads, "records": records}
