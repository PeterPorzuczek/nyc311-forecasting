from datetime import datetime
from zoneinfo import ZoneInfo


def extend_profile(profile, rows, timezone):
    result = {**(profile or {})}
    hours = dict(result.get("hours", {}))
    for row in rows:
        created = datetime.fromisoformat(row["created_date"].replace("Z", "+00:00"))
        if created.tzinfo is not None:
            created = created.astimezone(ZoneInfo(timezone))
        hour = str(created.hour)
        hours[hour] = hours.get(hour, 0) + 1
    result["hours"] = hours
    result["count"] = sum(hours.values())
    return result


def assess_maturity(cfg, age, qualified_reads, profile, previous=None):
    reasons = []
    if age < cfg.maturity_days:
        reasons.append("minimum_age_not_reached")
    if qualified_reads < cfg.maturity_min_reads:
        reasons.append("awaiting_separated_reread")
    hours = [int(hour) for hour, count in profile.get("hours", {}).items() if count]
    count = profile.get("count", 0)
    if count >= cfg.maturity_hour_check_min_count:
        if len(hours) < cfg.maturity_min_active_hours or max(hours, default=-1) < 22:
            reasons.append("source_day_has_missing_hours")
    previous_count = (previous or {}).get("count")
    revision_fraction = None
    if previous_count is not None:
        revision_fraction = abs(count - previous_count) / max(1, previous_count)
        if (max(count, previous_count) >= cfg.maturity_hour_check_min_count
                and revision_fraction > cfg.maturity_max_revision_fraction):
            reasons.append("daily_count_still_changing")
    return {"policy_version": "observed-day-v3", "status": "provisional" if reasons else "admitted",
            "reasons": reasons, "active_hours": len(hours), "latest_hour": max(hours, default=None),
            "hour_check_min_count": cfg.maturity_hour_check_min_count,
            "observed_count": count, "previous_observed_count": previous_count,
            "revision_fraction": revision_fraction, "source_finality_guaranteed": False}
