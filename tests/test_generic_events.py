import json

import pandas as pd
import pytest


def test_generic_panel_has_neutral_labels_and_keeps_incomplete_counts():
    from event_forecast.panel import prepare_daily_panel
    panel = prepare_daily_panel(
        [{"event_id": "1", "created_at": "2026-07-04T00:30:00Z", "area": "project", "category": "issue"}],
        start_date="2026-07-03", end_date="2026-07-04", complete_dates=["2026-07-03"],
        groups=[("project", "issue")], timezone="UTC",
    )
    assert list(panel.columns) == ["date", "area", "category", "count", "observed_count", "complete"]
    assert panel.iloc[0]["count"] == 0
    assert pd.isna(panel.iloc[1]["count"])
    assert panel.iloc[1].observed_count == 1


def test_calendar_policy_is_explicit_and_preserves_existing_hash(config):
    from nyc311.core.common import Config, ConfigError
    from nyc311.preparation.feature_engineer import calendar
    assert calendar("2026-12-25")["federal_holiday"] == 1
    assert calendar("2026-12-25", "none")["federal_holiday"] == 0
    legacy = Config(maturity_hour_check_min_count=1000)
    assert legacy.hash == "4fa2eb1bee39869af17e9cc6a877b6e8902080609a642dbf204c78557210fc2d"
    assert Config().hash != legacy.hash
    assert Config(holiday_calendar="none").hash != Config().hash
    with pytest.raises(ConfigError):
        Config(holiday_calendar="invalid").validate()


def test_generic_experiment_freezes_selection_before_all_holdouts(tmp_path, monkeypatch):
    from event_forecast import experiment
    from nyc311.core.common import ROOT
    fixture = ROOT / "examples" / "service_requests"
    coverage = json.loads((fixture / "coverage.json").read_text())
    coverage.update(holiday_calendar="none", groups=[[a, c] for a in coverage["areas"]
                                                   for c in [*coverage["categories"], "OTHER"]])
    coverage_path = tmp_path / "coverage.json"
    coverage_path.write_text(json.dumps(coverage))
    original = experiment.validate_candidate
    calls = []

    def observe(name, panel, config, evaluation_dates):
        if (tmp_path / "run" / "selection.json").exists():
            calls.append(name)
        return original(name, panel, config, evaluation_dates)

    monkeypatch.setattr(experiment, "validate_candidate", observe)
    report = experiment.run_example(fixture / "events.csv", coverage_path, tmp_path / "run")
    assert calls == [row["candidate"] for row in report["holdout_comparison"]]
    assert len(calls) == 3
    assert report["config"]["holiday_calendar"] == "none"
    assert report["roundtrip_predictions_equal"]
    assert set(pd.read_csv(tmp_path / "run" / "panel.csv").columns) >= {"area", "category", "count"}
    assert all("borough" not in row for row in report["forecasts"])


def test_generic_groups_do_not_add_an_unrequested_other_category():
    from event_forecast.experiment import experiment_config
    config = experiment_config({"areas": ["project"], "categories": ["issue"],
                                "groups": [["project", "issue"]], "timezone": "UTC", "holiday_calendar": "none"})
    assert config.groups == [("project", "issue")]


@pytest.mark.parametrize('missing', ['groups', 'holiday_calendar'])
def test_real_source_requires_explicit_group_and_calendar_choices(missing):
    from event_forecast.experiment import experiment_config
    coverage = {"areas": ["project"], "categories": ["issue"], "groups": [["project", "issue"]],
                "timezone": "UTC", "holiday_calendar": "none"}
    coverage.pop(missing)
    with pytest.raises(ValueError):
        experiment_config(coverage)


def test_generic_other_is_an_ordinary_category():
    from event_forecast.experiment import experiment_config
    config = experiment_config({"areas": ["team"], "categories": ["OTHER"], "groups": [["team", "OTHER"]],
                                "timezone": "UTC", "holiday_calendar": "none"})
    assert config.groups == [("team", "OTHER")]


def test_direct_module_artifact_loads_in_a_new_process(tmp_path):
    import subprocess
    import sys
    from nyc311.core.common import ROOT
    output = tmp_path / "direct"
    result = subprocess.run([sys.executable, "-m", "event_forecast.experiment", "--output", str(output)],
                            cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    loaded = subprocess.run([sys.executable, "-c",
                             "import pickle,sys; print(type(pickle.load(open(sys.argv[1], 'rb'))).__name__)",
                             str(output / "model.pickle")], cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert loaded.returncode == 0, loaded.stderr
