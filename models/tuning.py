"""Auditable, predeclared count-model trials on development dates only."""
from dataclasses import asdict, replace
from datetime import timedelta
import time

import numpy as np

from analytics.diagnostics import metrics
from models.count_model import GlobalCountModel
from models.output import integer_counts
from pipeline.common import ModelingError, day


def trial_grid():
    # Fixed before seeing any new holdout results. No early stopping on holdout.
    rows = [
        ("legacy_reproduction", "legacy", "Poisson", False, 6, 400, .05, 10),
        ("stationary_ablation", "stationary", "Poisson", False, 6, 400, .05, 10),
        ("seasonal_ablation", "seasonal", "Poisson", False, 6, 400, .05, 10),
        ("poisson_small", "seasonal", "Poisson", False, 4, 300, .05, 30),
        ("poisson_regularized", "seasonal", "Poisson", False, 4, 600, .03, 100),
        ("poisson_deep_regularized", "seasonal", "Poisson", False, 6, 600, .03, 100),
        ("offset_p2_100", "seasonal", "Poisson", True, 2, 100, .03, 100),
        ("offset_p2_300", "seasonal", "Poisson", True, 2, 300, .03, 100),
        ("offset_p3_100", "seasonal", "Poisson", True, 3, 100, .03, 30),
        ("offset_p3_300", "seasonal", "Poisson", True, 3, 300, .03, 100),
        ("offset_p4_300", "seasonal", "Poisson", True, 4, 300, .03, 100),
        ("offset_p4_600", "seasonal", "Poisson", True, 4, 600, .02, 100),
        ("legacy_mae_ablation", "legacy", "MAE", False, 6, 400, .05, 10),
        ("mae_small", "seasonal", "MAE", False, 4, 600, .05, 30),
        ("mae_deep", "seasonal", "MAE", False, 6, 600, .05, 30),
        ("offset_m2_100", "seasonal", "MAE", True, 2, 100, .05, 30),
        ("offset_m2_300", "seasonal", "MAE", True, 2, 300, .05, 100),
        ("offset_m4_100", "seasonal", "MAE", True, 4, 100, .05, 30),
        ("offset_m4_300", "seasonal", "MAE", True, 4, 300, .05, 100),
        ("offset_m4_600", "seasonal", "MAE", True, 4, 600, .03, 100),
    ]
    keys = ["name", "catboost_feature_set", "catboost_loss", "catboost_offset", "catboost_depth",
            "catboost_iterations", "catboost_learning_rate", "catboost_l2_leaf_reg"]
    return [dict(zip(keys, values, strict=True)) for values in rows]


def trial_config(config, spec):
    updates = {k: v for k, v in spec.items() if k != "name"}
    updates["feature_schema_version"] = "nyc311-features-v3" if spec["catboost_feature_set"] == "seasonal" else "nyc311-features-v2"
    return replace(config, **updates).validate()


def score_frame(frame, config, evaluation_dates, development_end=None):
    """The caller loads no holdout rows for tuning; guard this invariant too.

    Precomputed features are causal per target. Weekly fits only see labels
    through the first target's data cutoff. Later days update history, not fit.
    """
    dates = sorted(evaluation_dates)
    if development_end and (frame.date.max() > development_end or max(dates) > development_end):
        raise ModelingError("Holdout rows cannot enter development scoring")
    if not dates or not set(dates).issubset(set(frame.date)):
        raise ModelingError("Missing evaluation dates")
    records, refits, importance = [], [], []
    started = time.monotonic()
    for i in range(0, len(dates), config.refit_days):
        block = dates[i:i + config.refit_days]
        cutoff = (day(block[0]) - timedelta(days=config.maturity_days + 1)).isoformat()
        train = frame[frame.date <= cutoff]
        model = GlobalCountModel(config).fit_frame(train)
        evaluation = frame[frame.date.isin(block)]
        expected = model.predict_frame(evaluation)
        predictions = integer_counts(expected)
        if len(evaluation) != len(block) * len(config.groups) or evaluation.request_count.isna().any():
            raise ModelingError("Incomplete evaluation panel")
        for row, pred, mean in zip(evaluation.itertuples(), predictions, expected, strict=True):
            records.append({"date": row.date, "borough": row.borough, "complaint_type_group": row.complaint_type_group,
                            "y_true": int(row.request_count), "y_pred": int(pred), "expected_count": float(mean)})
        fitted = train[train.history_days >= config.min_feature_history_days]
        train_mae = metrics(fitted.request_count, integer_counts(model.predict_frame(fitted)))["mae"]
        refits.append({"cutoff": cutoff, "first_target": block[0], "last_target": block[-1],
                       "training_rows": model.training_rows, "train_mae": train_mae,
                       "validation_mae": metrics(evaluation.request_count, predictions)["mae"]})
        importance.append(model.feature_importance)
    result = metrics([r["y_true"] for r in records], [r["y_pred"] for r in records])
    fold_metrics = []
    for i in range(0, len(dates), config.fold_days):
        block = dates[i:i + config.fold_days]
        selected = [r for r in records if r["date"] in block]
        fold_metrics.append({"start": block[0], "end": block[-1], **metrics([r["y_true"] for r in selected], [r["y_pred"] for r in selected])})
    feature_importance = {k: float(np.mean([x.get(k, 0) for x in importance])) for k in importance[0]}
    return {"status": "ok", "metrics": result, "folds": fold_metrics, "refits": refits,
            "feature_importance": feature_importance, "records": records,
            "config": asdict(config), "config_hash": config.hash, "duration_seconds": time.monotonic() - started}
