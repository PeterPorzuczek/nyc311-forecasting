import pandas as pd
import pytest


def build(events, complete_dates):
    from nyc311.preparation.event_panel import prepare_event_panel
    return prepare_event_panel(
        events, start_date="2026-01-01", end_date="2026-01-03",
        complete_dates=complete_dates, groups=[("TEAM_A", "Access"), ("TEAM_A", "OTHER")],
        timezone="America/New_York",
    )


def event(key="one", timestamp="2026-01-01T12:00:00", category="Access"):
    return {"event_id": key, "created_at": timestamp, "area": "TEAM_A", "category": category}


def test_identity_deduplication_and_missing_days_are_not_zero():
    panel = build([event(), event()], ["2026-01-01", "2026-01-02"])
    assert panel.request_count.iloc[:4].tolist() == [1, 0, 0, 0]
    assert panel.request_count.iloc[4:].isna().all()
    assert panel.observed_count.tolist() == [1, 0, 0, 0, 0, 0]


def test_incomplete_day_retains_observations_without_admitting_labels():
    panel = build([event(timestamp="2026-01-03T12:00:00")], ["2026-01-01"])
    last = panel[(panel.date == "2026-01-03") & (panel.complaint_type_group == "Access")].iloc[0]
    assert last.observed_count == 1
    assert pd.isna(last.request_count)


def test_timezone_is_applied_before_assigning_a_day():
    panel = build([event(timestamp="2026-01-02T01:00:00Z")], ["2026-01-01"])
    assert panel.iloc[0].request_count == 1


@pytest.mark.parametrize("events", [
    [event(), event(timestamp="2026-01-02T12:00:00")],
    [event(category="Unknown")],
    [event(key="")],
    [event(timestamp=None)],
    [event(timestamp="2025-12-31T12:00:00")],
])
def test_ambiguous_or_unmapped_events_are_rejected(events):
    with pytest.raises(ValueError):
        build(events, ["2026-01-01"])


def test_false_coverage_dates_are_rejected():
    with pytest.raises(ValueError):
        build([], ["2026-01-04"])
