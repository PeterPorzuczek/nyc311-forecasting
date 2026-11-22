import numpy as np


class StabilityManager:
    def diagnose(self, values, window_days=28):
        values = np.asarray(values, dtype=float)
        if len(values) < 2 * window_days or not np.isfinite(values).all():
            return {"status": "not_applicable", "reason": "insufficient_complete_history", "trimmed": False}
        before, after = values[-2 * window_days:-window_days], values[-window_days:]
        return {"status": "ok", "previous_mean": float(before.mean()), "recent_mean": float(after.mean()),
                "mean_shift": float(after.mean() - before.mean()), "trimmed": False,
                "interpretation": "descriptive drift only; no automatic regime deletion"}
