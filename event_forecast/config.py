from dataclasses import dataclass, field, replace

from nyc311.core.common import Config


@dataclass
class EventConfig(Config):
    source: str = 'event-count-csv'
    endpoint: str = ''
    category_mapping_version: str = 'event-categories-v1'
    panel_groups: list = field(default_factory=list)
    extra_baselines: tuple = ()

    def validate(self):
        if tuple(self.extra_baselines) not in ((), ("rolling_mean28",)):
            raise ValueError("Unsupported extra baseline configuration")
        Config.validate(replace(self, categories=[value for value in self.categories if value != "OTHER"]))
        if (not self.boroughs or not self.categories or len(set(self.boroughs)) != len(self.boroughs)
                or len(set(self.categories)) != len(self.categories)):
            raise ValueError("Event areas and categories must be nonempty and distinct")
        return self

    @property
    def groups(self):
        return [tuple(group) for group in self.panel_groups]


def experiment_config(coverage):
    synthetic = coverage.get("data_kind") == "synthetic"
    if not synthetic and not {"groups", "holiday_calendar"}.issubset(coverage):
        raise ValueError("Event experiments require explicit groups and holiday_calendar")
    options = dict(coverage.get("experiment", {}))
    allowed = {"min_train_days", "folds", "fold_days", "holdout_days", "maturity_days", "refit_days",
               "catboost_iterations", "catboost_depth", "catboost_loss", "catboost_feature_set",
               "catboost_offset", "feature_schema_version", "extra_baselines"}
    if set(options) - allowed:
        raise ValueError("Unknown experiment option")
    defaults = dict(min_train_days=28, folds=2, fold_days=7, holdout_days=7,
                    catboost_iterations=40, catboost_depth=4, cpu_threads=1)
    defaults.update(options)
    defaults["feature_schema_version"] = defaults.get("feature_schema_version", "event-count-features-v2").replace("nyc311-features-", "event-count-features-")
    groups = coverage.get("groups", [(area, category) for area in coverage["areas"]
                                     for category in [*coverage["categories"], "OTHER"]])
    categories = list(coverage["categories"])
    if synthetic and "OTHER" not in categories:
        categories.append("OTHER")
    if any(not isinstance(group, (list, tuple)) or len(group) != 2 or group[0] not in coverage["areas"]
           or group[1] not in categories for group in groups):
        raise ValueError("Groups must use the declared area and category labels")
    return EventConfig(
        boroughs=coverage["areas"], categories=categories, unknown_policy="exclude",
        business_timezone=coverage["timezone"], holiday_calendar=coverage.get("holiday_calendar", "us_federal"),
        panel_groups=groups, **defaults,
    ).validate()


