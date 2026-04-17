import os
from datetime import datetime, timedelta, timezone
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
