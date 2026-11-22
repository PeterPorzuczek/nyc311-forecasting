"""One causal feature contract for training, rolling validation and future dates."""
from datetime import timedelta

import numpy as np
import pandas as pd

from pipeline.common import day

GROUP = ["borough", "complaint_type_group"]
LAGS = (1, 2, 3, 7, 14, 21, 28)
WINDOWS = (7, 14, 28)


def calendar(date_value):
    value = day(date_value)
    return {"dow": value.weekday(), "weekend": int(value.weekday() >= 5), "month": value.month,
            "dow_sin": np.sin(2 * np.pi * value.weekday() / 7), "dow_cos": np.cos(2 * np.pi * value.weekday() / 7)}


class FeatureEngineer:
    def __init__(self, config):
        self.cfg = config

    def for_date(self, panel, target_date, data_through_date):
        target, through = day(target_date), day(data_through_date)
        available = panel[(panel.date <= through.isoformat()) & (panel.date < target.isoformat())].copy()
        values = {(r.date, r.borough, r.complaint_type_group): float(r.request_count)
                  for r in available.itertuples() if pd.notna(r.request_count)}
        output = []
        city = available.groupby("date").request_count.sum(min_count=1)
        borough = available.groupby(["date", "borough"]).request_count.sum(min_count=1)
        category = available.groupby(["date", "complaint_type_group"]).request_count.sum(min_count=1)
        for area, cat in self.cfg.groups:
            row = {"date": target.isoformat(), "borough": area, "complaint_type_group": cat, **calendar(target)}
            series = sorted((d, y) for (d, b, c), y in values.items() if b == area and c == cat)
            for lag in LAGS:
                row[f"lag_{lag}"] = values.get(((target - timedelta(days=lag)).isoformat(), area, cat), np.nan)
            for window in WINDOWS:
                vals = [values.get(((target - timedelta(days=i)).isoformat(), area, cat), np.nan) for i in range(1, window + 1)]
                finite = np.asarray(vals)[np.isfinite(vals)]
                row[f"available_{window}"] = len(finite)
                for name, function in (("mean", np.mean), ("sum", np.sum), ("std", np.std)):
                    row[f"rolling_{name}_{window}"] = float(function(finite)) if len(finite) else np.nan
            same = [y for d, y in series if day(d).weekday() == target.weekday()][-4:]
            row["same_weekday_mean"] = float(np.mean(same)) if same else np.nan
            row["history_days"] = len(series)
            row["last_available_count"] = series[-1][1] if series else np.nan
            row["effective_horizon"] = (target - through).days
            row["data_staleness"] = (target - through).days - 1
            row["city_at_cutoff"] = city.get(through.isoformat(), np.nan)
            row["borough_at_cutoff"] = borough.get((through.isoformat(), area), np.nan)
            row["category_at_cutoff"] = category.get((through.isoformat(), cat), np.nan)
            # Static configured vocabulary: no estimator is fitted to future data.
            for i, name in enumerate(self.cfg.boroughs + ["UNKNOWN"]):
                row[f"borough_{i}"] = int(area == name)
            for i, name in enumerate(self.cfg.categories + ["OTHER"]):
                row[f"category_{i}"] = int(cat == name)
            output.append(row)
        return pd.DataFrame(output)

    def training_frame(self, panel):
        outputs = []
        for target in sorted(panel.date.unique()):
            through = day(target) - timedelta(days=self.cfg.maturity_days + 1)
            rows = self.for_date(panel, target, through)
            labels = panel[panel.date == target][["date", *GROUP, "request_count"]]
            outputs.append(rows.merge(labels, on=["date", *GROUP], validate="one_to_one"))
        return pd.concat(outputs, ignore_index=True) if outputs else pd.DataFrame()

    @staticmethod
    def matrix(frame):
        return frame.drop(columns=["date", *GROUP, "request_count"], errors="ignore").astype("float32")
