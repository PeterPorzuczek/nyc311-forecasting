from event_forecast.panel import prepare_daily_panel


def prepare_event_panel(events, **kwargs):
    return prepare_daily_panel(events, **kwargs).rename(
        columns={"area": "borough", "category": "complaint_type_group", "count": "request_count"}
    )
