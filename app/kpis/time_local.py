"""TZ helpers for KPI calculators.

All calculators MUST go through these helpers — never call `datetime(..., 'localtime')`
in SQL and never truncate naive UTC to date. DST correctness requires tz-aware
arithmetic at every boundary.
"""
from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

HourBucket = Literal["morning", "afternoon", "evening", "night"]


def to_local_dt(ts_utc_naive: datetime, tz: ZoneInfo) -> datetime:
    """Interpret `ts_utc_naive` as UTC and convert to `tz`. Result is tz-aware."""
    if ts_utc_naive.tzinfo is not None:
        return ts_utc_naive.astimezone(tz)
    return ts_utc_naive.replace(tzinfo=timezone.utc).astimezone(tz)


def to_local_date(ts_utc_naive: datetime, tz: ZoneInfo) -> date:
    return to_local_dt(ts_utc_naive, tz).date()


def iter_local_days(from_utc: datetime, to_utc: datetime, tz: ZoneInfo) -> Iterator[date]:
    """Yield every local date from `from_utc` to `to_utc` inclusive.

    DST-safe: advances via `date + timedelta(days=1)` (date arithmetic — no
    datetime subtraction that could misfire on DST boundaries).
    """
    start_d = to_local_date(from_utc, tz)
    end_d = to_local_date(to_utc, tz)
    current = start_d
    while current <= end_d:
        yield current
        current = current + timedelta(days=1)


def bucket_of_hour(hour: int) -> HourBucket:
    """Map a 0-23 hour to the four time-of-day buckets.

    Ranges: morning=[6,12), afternoon=[12,18), evening=[18,23), night={23} ∪ [0,6).
    """
    if 6 <= hour < 12:
        return "morning"
    if 12 <= hour < 18:
        return "afternoon"
    if 18 <= hour < 23:
        return "evening"
    return "night"


def attribute_minutes_by_local_hour(
    start_utc_naive: datetime,
    end_utc_naive: datetime,
    tz: ZoneInfo,
) -> dict[int, int]:
    """Split a session's minutes into buckets keyed by local wall-clock hour.

    Iterates minute by minute in UTC and converts each minute's instant to the
    target tz. This is O(duration_min) per session but DST-correct by
    construction — no reliance on wall-clock arithmetic across transitions.
    """
    total_minutes = int((end_utc_naive - start_utc_naive).total_seconds() // 60)
    if total_minutes <= 0:
        return {}
    result: dict[int, int] = {}
    base = start_utc_naive.replace(tzinfo=timezone.utc)
    for i in range(total_minutes):
        ts_local = (base + timedelta(minutes=i)).astimezone(tz)
        h = ts_local.hour
        result[h] = result.get(h, 0) + 1
    return result


def attribute_minutes_by_local_weekday_hour(
    start_utc_naive: datetime,
    end_utc_naive: datetime,
    tz: ZoneInfo,
) -> dict[tuple[int, int], int]:
    """Split minutes into (weekday, hour) buckets. weekday: 0=Mon, 6=Sun (ISO).

    Same per-minute strategy as `attribute_minutes_by_local_hour` —
    DST-correct by construction.
    """
    total_minutes = int((end_utc_naive - start_utc_naive).total_seconds() // 60)
    if total_minutes <= 0:
        return {}
    result: dict[tuple[int, int], int] = {}
    base = start_utc_naive.replace(tzinfo=timezone.utc)
    for i in range(total_minutes):
        ts_local = (base + timedelta(minutes=i)).astimezone(tz)
        key = (ts_local.weekday(), ts_local.hour)
        result[key] = result.get(key, 0) + 1
    return result
