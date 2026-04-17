"""Productivity calculator: sessions, focus ratio, best hour, hour distribution."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.kpis.queries import fetch_completed_entries_in_range
from app.kpis.schemas import HourDistribution, ProductivityResponse
from app.kpis.time_local import attribute_minutes_by_local_hour, bucket_of_hour


def productivity(
    db: Session,
    *,
    user_id: int,
    project_id: int | None,
    from_utc_naive: datetime,
    to_utc_naive: datetime,
    tz: ZoneInfo,
) -> ProductivityResponse:
    """Pure function over the session set in [from, to).

    Three session-length buckets (summing to 1.0 when any session exists):
      * abandoned: < 10 min
      * regular:  10 ≤ x < 45 min
      * focus:    ≥ 45 min

    `best_hour_of_day` and `hour_distribution` are computed in the local tz
    via per-minute attribution (DST-correct by construction)."""
    rows = fetch_completed_entries_in_range(
        db,
        user_id=user_id,
        project_id=project_id,
        from_utc_naive=from_utc_naive,
        to_utc_naive=to_utc_naive,
    )

    total_minutes = 0
    abandoned = 0
    regular = 0
    focus = 0
    minutes_per_hour: dict[int, int] = {}

    for _, start, end in rows:
        duration = int((end - start).total_seconds() // 60)
        if duration <= 0:
            continue
        total_minutes += duration
        if duration < 10:
            abandoned += 1
        elif duration < 45:
            regular += 1
        else:
            focus += 1
        for hour, minutes in attribute_minutes_by_local_hour(start, end, tz).items():
            minutes_per_hour[hour] = minutes_per_hour.get(hour, 0) + minutes

    total_sessions = abandoned + regular + focus

    minutes_per_hour_list = [minutes_per_hour.get(h, 0) for h in range(24)]

    if total_sessions == 0:
        return ProductivityResponse(
            total_minutes=0,
            total_sessions=0,
            avg_session_minutes=0.0,
            abandoned_ratio=0.0,
            regular_ratio=0.0,
            focus_ratio=0.0,
            abandoned_sessions=0,
            regular_sessions=0,
            focus_sessions=0,
            best_hour_of_day=None,
            hour_distribution=HourDistribution(morning=0, afternoon=0, evening=0, night=0),
            minutes_per_hour=[0] * 24,
        )

    best_hour = max(minutes_per_hour.items(), key=lambda kv: kv[1])[0] if minutes_per_hour else None

    dist = {"morning": 0, "afternoon": 0, "evening": 0, "night": 0}
    for hour, minutes in minutes_per_hour.items():
        dist[bucket_of_hour(hour)] += minutes

    return ProductivityResponse(
        total_minutes=total_minutes,
        total_sessions=total_sessions,
        avg_session_minutes=round(total_minutes / total_sessions, 1),
        abandoned_ratio=abandoned / total_sessions,
        regular_ratio=regular / total_sessions,
        focus_ratio=focus / total_sessions,
        abandoned_sessions=abandoned,
        regular_sessions=regular,
        focus_sessions=focus,
        best_hour_of_day=best_hour,
        hour_distribution=HourDistribution(**dist),
        minutes_per_hour=minutes_per_hour_list,
    )
