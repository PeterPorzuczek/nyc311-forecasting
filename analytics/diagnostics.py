"""Structured quality/model diagnostics; undefined tests remain undefined."""
import numpy as np


def metrics(actual, predicted):
    y, pred = np.asarray(actual, dtype=float), np.asarray(predicted, dtype=float)
    valid = np.isfinite(y) & np.isfinite(pred)
    y, pred = y[valid], pred[valid]
    if not len(y):
        return {"mae": None, "rmse": None, "wape": None, "bias": None, "n": 0,
                "reason": "no_mature_labels", "omitted": int(len(valid))}
    error = pred - y
    return {"mae": float(np.abs(error).mean()), "rmse": float(np.sqrt(np.mean(error ** 2))),
            "bias": float(error.mean()), "wape": float(np.abs(error).sum() / y.sum()) if y.sum() else None,
            "wape_reason": None if y.sum() else "zero_actual_denominator", "n": len(y), "omitted": int((~valid).sum())}


class QuantDiagnostics:
    @staticmethod
    def describe_counts(series):
        y = np.asarray(series, dtype=float)
        valid = y[np.isfinite(y)]
        return {"n": len(valid), "missing": int(len(y)-len(valid)),
                "zero_days": int((valid == 0).sum()),
                "mean": float(valid.mean()) if len(valid) else None,
                "std": float(valid.std()) if len(valid) else None,
                "max": float(valid.max()) if len(valid) else None}
