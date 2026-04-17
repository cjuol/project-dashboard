"""Patterns calculator: heatmap, days worked, median gap, streaks."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.kpis.queries import (
    fetch_all_entry_starts,
    fetch_completed_with_project_name,
    fetch_entry_starts_in_range,
)
from app.kpis.schemas import HeatmapCell, PatternsResponse
from app.kpis.time_local import (
    attribute_minutes_by_local_weekday_hour,
    iter_local_days,
    to_local_date,
)

GAP_CAP_HOURS = 168.0  # 7 days — anything longer distorts the median


def _longest_streak(dates_local: set[date]) -> int:
    """Longest run of consecutive local-dates in `dates_local`.

    Iterates via `date + timedelta(days=1)` — pure date arithmetic, DST-safe
    (a DST transition does not change calendar-date boundaries)."""
    if not dates_local:
        return 0
    sorted_dates = sorted(dates_local)
    best = 1
    current = 1
    for i in range(1, len(sorted_dates)):
        if sorted_dates[i] == sorted_dates[i - 1] + timedelta(days=1):
            current += 1
            best = max(best, current)
        else:
            current = 1
    return best


def _current_streak(dates_local: set[date], today_local: date) -> int:
    """Streak ending today or yesterday (per spec). Walks backward from the
    anchor date via `date - timedelta(days=1)`."""
    if today_local in dates_local:
        anchor = today_local
    elif (today_local - timedelta(days=1)) in dates_local:
        anchor = today_local - timedelta(days=1)
    else:
        return 0
    count = 0
    cursor = anchor
    while cursor in dates_local:
        count += 1
        cursor = cursor - timedelta(days=1)
    return count


def _median_gap_hours_per_project(
    rows: list[tuple[str, datetime, datetime]],
) -> dict[str, float]:
    """Median gap (in hours) between consecutive sessions per project.

    Gap = start_of_next - end_of_prev. Negative gaps (overlaps) skipped.
    Each gap capped at GAP_CAP_HOURS before entering the median calc —
    keeps abandoned-project outliers from dominating.

    Projects with <2 completed sessions yield no entry in the output."""
    by_project: dict[str, list[tuple[datetime, datetime]]] = defaultdict(list)
    for name, start, end in rows:
        by_project[name].append((start, end))

    result: dict[str, float] = {}
    for project_name, pairs in by_project.items():
        pairs.sort(key=lambda p: p[0])
        gaps: list[float] = []
        for i in range(1, len(pairs)):
            prev_end = pairs[i - 1][1]
            curr_start = pairs[i][0]
            seconds = (curr_start - prev_end).total_seconds()
            if seconds < 0:
                continue
            gap_hours = min(seconds / 3600.0, GAP_CAP_HOURS)
            gaps.append(gap_hours)
        if gaps:
            result[project_name] = round(median(gaps), 1)
    return result


def patterns(
    db: Session,
    *,
    user_id: int,
    project_id: int | None,
    from_utc_naive: datetime,
    to_utc_naive: datetime,
    tz: ZoneInfo,
) -> PatternsResponse:
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    today_local = to_local_date(now_utc, tz)

    # ── Heatmap over the queried range ───────────────────────────────────
    range_rows = fetch_completed_with_project_name(
        db,
        user_id=user_id,
        project_id=project_id,
        from_utc_naive=from_utc_naive,
        to_utc_naive=to_utc_naive,
    )
    heatmap_accum: dict[tuple[int, int], int] = defaultdict(int)
    for _, start, end in range_rows:
        for key, minutes in attribute_minutes_by_local_weekday_hour(
            start, end, tz
        ).items():
            heatmap_accum[key] += minutes
    heatmap = [
        HeatmapCell(day_of_week=dow, hour=h, minutes=m)
        for (dow, h), m in sorted(heatmap_accum.items())
        if m > 0
    ]

    # ── Days worked / not worked over the LAST 30 DAYS (fixed window) ────
    window_30_from = now_utc - timedelta(days=30)
    starts_30d = fetch_entry_starts_in_range(
        db,
        user_id=user_id,
        project_id=project_id,
        from_utc_naive=window_30_from,
        to_utc_naive=now_utc,
    )
    dates_with_activity_30d = {to_local_date(ts, tz) for _, ts, _ in starts_30d}
    last_30_days_set = set(
        iter_local_days(now_utc - timedelta(days=29), now_utc, tz)
    )
    days_worked = len(dates_with_activity_30d & last_30_days_set)
    days_not_worked = len(last_30_days_set) - days_worked

    # ── Median gap between sessions per project (within queried range) ───
    median_gap = _median_gap_hours_per_project(range_rows)

    # ── Streaks over the FULL HISTORY ────────────────────────────────────
    all_starts = fetch_all_entry_starts(db, user_id=user_id)
    all_dates_local = {to_local_date(ts, tz) for ts in all_starts}
    longest = _longest_streak(all_dates_local)
    current = _current_streak(all_dates_local, today_local)

    return PatternsResponse(
        heatmap=heatmap,
        days_worked_last_30d=days_worked,
        days_not_worked_last_30d=days_not_worked,
        median_gap_between_sessions_hours=median_gap,
        longest_streak_days=longest,
        current_streak_days=current,
    )
