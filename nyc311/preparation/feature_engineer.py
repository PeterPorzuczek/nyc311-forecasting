from datetime import timedelta
from functools import lru_cache

import numpy as np
import pandas as pd
from pandas.tseries.holiday import USFederalHolidayCalendar

from nyc311.core.common import day

GROUP = ["borough", "complaint_type_group"]
CATEGORICAL = GROUP + ["series_id", "weekday_category"]
LAGS = (7, 14, 21, 28)
WINDOWS = (7, 28)


@lru_cache(maxsize=32)
def holidays(year):
    return set(USFederalHolidayCalendar().holidays(f"{year-1}-01-01", f"{year+1}-12-31").date)


def calendar(date_value, holiday_calendar="us_federal"):
    value = day(date_value)
    if holiday_calendar not in ("us_federal", "none"):
        raise ValueError("Unknown holiday calendar")
    known = holidays(value.year) if holiday_calendar == "us_federal" else set()
    phase = 2 * np.pi * (value.timetuple().tm_yday - 1) / 365.25
    return {"dow": value.weekday(), "weekend": int(value.weekday() >= 5), "month": value.month,
            "year_sin": np.sin(phase), "year_cos": np.cos(phase),
            "federal_holiday": int(value in known), "before_holiday": int(value + timedelta(days=1) in known),
            "after_holiday": int(value - timedelta(days=1) in known)}


class FeatureEngineer:
    def __init__(self, config):
        self.cfg = config

    def for_date(self, panel, target_date, data_through_date):
        target, through = day(target_date), day(data_through_date)
        available = panel[(panel.date <= through.isoformat()) & (panel.date < target.isoformat())]
        output = []
        grouped = {key: value.sort_values("date") for key, value in available.groupby(GROUP, sort=False)}
        for area, cat in self.cfg.groups:
            series = grouped.get((area, cat), pd.DataFrame(columns=["date", "request_count"]))
            values = {r.date: float(r.request_count) for r in series.itertuples() if pd.notna(r.request_count)}
            row = {"date": target.isoformat(), "borough": area, "complaint_type_group": cat,
                   **calendar(target, self.cfg.holiday_calendar)}
            for lag in LAGS:
                row[f"lag_{lag}"] = values.get((target - timedelta(days=lag)).isoformat(), np.nan)
            for lag in (0, 1, 2, 6):
                row[f"cutoff_lag_{lag}"] = values.get((through - timedelta(days=lag)).isoformat(), np.nan)
            for window in WINDOWS:
                recent = np.asarray([values.get((through - timedelta(days=i)).isoformat(), np.nan) for i in range(window)])
                finite = recent[np.isfinite(recent)]
                row[f"available_{window}"] = len(finite)
                row[f"rolling_mean_{window}"] = float(np.mean(finite)) if len(finite) else np.nan
                row[f"rolling_std_{window}"] = float(np.std(finite)) if len(finite) else np.nan
            earlier = np.asarray([values.get((through - timedelta(days=i)).isoformat(), np.nan) for i in range(7, 14)])
            earlier = earlier[np.isfinite(earlier)]
            row["weekly_trend"] = row["rolling_mean_7"] - float(np.mean(earlier)) if len(earlier) else np.nan
            same = [y for d, y in values.items() if day(d).weekday() == target.weekday()][-4:]
            row["same_weekday_mean"] = float(np.mean(same)) if same else np.nan
            row["history_days"] = len(values)
            row["last_available_count"] = next(reversed(values.values())) if values else np.nan
            row["effective_horizon"] = (target - through).days
            row["data_staleness"] = (target - through).days - 1
            if self.cfg.feature_schema_version in ("nyc311-features-v3", "event-count-features-v3"):
                same8 = [y for d, y in values.items() if day(d).weekday() == target.weekday()][-8:]
                same4 = same8[-4:]
                row.update(series_id=area + "|" + cat, weekday_category=str(target.weekday()))
                for name, value in (("same_weekday_median4", np.median(same4) if same4 else np.nan),
                                    ("same_weekday_mean8", np.mean(same8) if same8 else np.nan),
                                    ("same_weekday_std4", np.std(same4) if same4 else np.nan)):
                    row[name] = float(value)
                row["same_weekday_trend"] = ((np.mean(same4[-2:]) - np.mean(same4[:2])) / (row["same_weekday_mean"] + 1)
                                               if len(same4) == 4 else np.nan)
                row["level_ratio_7_28"] = (row["rolling_mean_7"] + 1) / (row["rolling_mean_28"] + 1)


                ratios = []
                for i in range(14):
                    recent_day = through - timedelta(days=i)
                    actual = values.get(recent_day.isoformat())
                    past = [values.get((recent_day - timedelta(days=7*j)).isoformat()) for j in range(1, 5)]
                    past = [v for v in past if v is not None]
                    ratios.append((actual + 1) / (np.mean(past) + 1) if actual is not None and len(past) >= 2 else np.nan)
                for window in (7, 14):
                    valid = np.asarray(ratios[:window])
                    valid = valid[np.isfinite(valid)]
                    row[f"weekday_adjusted_ratio_{window}"] = float(np.mean(valid)) if len(valid) else np.nan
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
        result = frame.drop(columns=["date", "request_count"], errors="ignore").copy()
        for name in result:
            result[name] = result[name].astype(str) if name in CATEGORICAL else result[name].astype("float32")
        return result
