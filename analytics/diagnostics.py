"""Structured quality/model diagnostics; undefined tests remain undefined."""
import warnings

import numpy as np
from statsmodels.stats.diagnostic import acorr_ljungbox
from statsmodels.tsa.stattools import adfuller, kpss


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
    def run_stationarity_tests(series):
        y = np.asarray(series, dtype=float)
        y = y[np.isfinite(y)]
        if len(y) < 21 or np.ptp(y) == 0:
            return {"status": "not_applicable", "reason": "short_or_constant_series", "adf_p": None, "kpss_p": None}
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                return {"status": "ok", "adf_p": float(adfuller(y, maxlag=min(7, len(y) // 2 - 2), autolag="AIC")[1]),
                        "kpss_p": float(kpss(y, regression="c", nlags="auto")[1]), "n": len(y)}
        except (ValueError, np.linalg.LinAlgError) as exc:
            return {"status": "not_applicable", "reason": type(exc).__name__, "adf_p": None, "kpss_p": None}

    @staticmethod
    def residuals(values):
        y = np.asarray(values, dtype=float)
        if len(y) < 21 or not np.isfinite(y).all() or np.ptp(y) == 0:
            return {"status": "not_applicable", "reason": "short_constant_or_invalid_residuals"}
        return {"status": "ok", "ljung_box_lag7_p": float(acorr_ljungbox(y, lags=[7], return_df=True).lb_pvalue.iloc[0])}
