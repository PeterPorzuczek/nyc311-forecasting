from nyc311.modeling.validation import baseline_names, candidate_names
from nyc311.core.common import ModelingError


class ModelSelector:
    def __init__(self, config):
        self.cfg = config

    def select(self, results):
        names = candidate_names(self.cfg)
        successful = [r for r in results if r["candidate"] in names and r["status"] == "ok" and r["metrics"]["mae"] is not None]
        baselines = [r for r in successful if r["candidate"] in baseline_names(self.cfg)]
        if not baselines:
            raise ModelingError("No valid baseline: no forecast")
        def rank(r):
            return (round(r["metrics"]["mae"], 10), names.index(r["candidate"]))
        base = min(baselines, key=rank)
        best = min(successful, key=rank)
        denom = base["metrics"]["mae"]
        gain = (denom - best["metrics"]["mae"]) / denom if denom else 0.0
        reason = "lowest_selection_MAE"
        if best["candidate"] not in baseline_names(self.cfg) and gain < self.cfg.min_baseline_gain:
            best, gain, reason = base, 0.0, "catboost_gain_below_threshold"
        return {"selected_model": best["candidate"], "selection_reason": reason,
                "baseline": base["candidate"], "baseline_mae": denom, "improvement_over_baseline": gain,
                "primary_metric": "MAE", "aggregation_method": "equal_weight_required_group_day_rows",
                "tie_break_rule": list(candidate_names(self.cfg)), "minimal_gain": self.cfg.min_baseline_gain,
                "holdout_used_for_selection": False,
                "fallback_reason": "catboost_candidate_failed" if not any(r["candidate"] == candidate_names(self.cfg)[-1] for r in successful) else None}
