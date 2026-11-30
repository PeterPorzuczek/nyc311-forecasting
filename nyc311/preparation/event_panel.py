from collections import Counter
from zoneinfo import ZoneInfo

import pandas as pd

from nyc311.core.common import dates, local_created_date


def prepare_event_panel(events, *, start_date, end_date, complete_dates, groups, timezone):
    ZoneInfo(timezone)
    calendar = list(dates(start_date, end_date))
    groups = [tuple(group) for group in groups]
    if not calendar or not groups or len(set(groups)) != len(groups):
        raise ValueError("A nonempty date range and unique groups are required")
    if any(len(group) != 2 or any(not isinstance(value, str) or not value.strip() for value in group) for group in groups):
        raise ValueError("Each group must contain two nonempty labels")
    complete = set(complete_dates)
    if not complete.issubset(calendar):
        raise ValueError("Coverage dates must be inside the requested date range")
    known_groups, known_dates = set(groups), set(calendar)
    seen, counts = {}, Counter()
    for event in events:
        key = event.get("event_id")
        if not isinstance(key, str) or not key.strip():
            raise ValueError("Every event needs a nonempty string identity")
        if not isinstance(event.get("created_at"), str) or not event["created_at"].strip():
            raise ValueError("Every event needs a timestamp string")
        try:
            created = local_created_date(event["created_at"], timezone)
            group = (event["area"], event["category"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Event requires created_at, area and category") from exc
        if created not in known_dates or group not in known_groups:
            raise ValueError("Event date or group is outside the declared panel")
        identity = (created, *group)
        if key in seen and seen[key] != identity:
            raise ValueError("Conflicting event identity requires explicit revision resolution")
        if key not in seen:
            counts[identity] += 1
            seen[key] = identity
    return pd.DataFrame([
        {"date": date, "borough": area, "complaint_type_group": category,
         "request_count": counts[date, area, category] if date in complete else float("nan"),
         "observed_count": counts[date, area, category], "complete": date in complete}
        for date in calendar for area, category in groups
    ])
