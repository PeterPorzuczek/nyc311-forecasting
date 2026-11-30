import numpy as np

from nyc311.core.common import ModelingError, day


class SeasonalBaseline:
    def __init__(self, config, weeks=1):
        self.cfg, self.weeks = config, weeks
        self.failures = []

    def fit(self, panel):
        return self

    def predict(self, panel, target_date, through):
        result = []
        history = panel[(panel.date <= str(through)) & (panel.date < str(target_date))]
        for area, cat in self.cfg.groups:
            series = history[(history.borough == area) & (history.complaint_type_group == cat)].dropna(subset=["request_count"]).sort_values("date")
            same = series[series.date.map(lambda x: day(x).weekday() == day(target_date).weekday())]
            if same.empty:
                raise ModelingError(f"No available same-weekday baseline for {area}/{cat}")
            result.append(float(np.mean(same.request_count.tail(self.weeks))))
        return np.asarray(result)
