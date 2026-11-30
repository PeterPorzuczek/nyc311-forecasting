from collections import Counter
from zoneinfo import ZoneInfo

import pandas as pd

from datetime import date, datetime, timedelta
import re


def dates(start, end):
    if any(not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) for value in (start, end)):
        raise ValueError("Dates must use YYYY-MM-DD")
    value, end = date.fromisoformat(start), date.fromisoformat(end)
    while value <= end:
        yield value.isoformat()
        value += timedelta(days=1)


def local_created_date(value, timezone):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(ZoneInfo(timezone))
    return parsed.date().isoformat()


def prepare_daily_panel(events, *, start_date, end_date, complete_dates, groups, timezone):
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
        {"date": date, "area": area, "category": category,
         "count": counts[date, area, category] if date in complete else float("nan"),
         "observed_count": counts[date, area, category], "complete": date in complete}
        for date in calendar for area, category in groups
    ])
