import os
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo


def _tz() -> ZoneInfo:
    return ZoneInfo(os.getenv("DASHBOARD_TZ", "Europe/Madrid"))


def day_bounds(now_utc_naive: datetime) -> tuple[datetime, datetime, datetime]:
    tz = _tz()
    local = now_utc_naive.replace(tzinfo=timezone.utc).astimezone(tz)
    today_local = local.replace(hour=0, minute=0, second=0, microsecond=0)
    week_local = today_local - timedelta(days=today_local.weekday())
    month_local = today_local.replace(day=1)

    def to_utc_naive(dt: datetime) -> datetime:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)

    return to_utc_naive(today_local), to_utc_naive(week_local), to_utc_naive(month_local)


def overlap_minutes(
    start: datetime,
    end: datetime | None,
    window_start: datetime,
    window_end: datetime,
) -> int:
    """Minutes of ``[start, end]`` that fall inside ``[window_start, window_end]``.

    All arguments are UTC-naive. An active entry (``end=None``) is treated as
    running until ``window_end``, so its elapsed time is attributed to the
    window it actually spans rather than to its start day."""
    effective_end = window_end if end is None else end
    s = max(start, window_start)
    e = min(effective_end, window_end)
    if e <= s:
        return 0
    return int((e - s).total_seconds() // 60)


def minutes_by_local_date(
    start_utc: datetime,
    end_utc: datetime,
) -> dict[date, int]:
    """Split an entry's elapsed minutes across local calendar dates.

    DST-correct: every day boundary is built as a tz-aware local midnight and
    converted back to UTC, so a DST transition never misattributes minutes.
    """
    tz = _tz()
    start_local = start_utc.replace(tzinfo=timezone.utc).astimezone(tz)
    end_local = end_utc.replace(tzinfo=timezone.utc).astimezone(tz)
    result: dict[date, int] = {}
    d = start_local.date()
    last = end_local.date()
    while d <= last:
        nxt = d + timedelta(days=1)
        day_start = datetime(d.year, d.month, d.day, tzinfo=tz)
        day_end = datetime(nxt.year, nxt.month, nxt.day, tzinfo=tz)
        s = max(start_utc, day_start.astimezone(timezone.utc).replace(tzinfo=None))
        e = min(end_utc, day_end.astimezone(timezone.utc).replace(tzinfo=None))
        minutes = int((e - s).total_seconds() // 60)
        if minutes > 0:
            result[d] = result.get(d, 0) + minutes
        d = nxt
    return result
