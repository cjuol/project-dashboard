"""Raw SQL helpers for KPI calculators.

SQL-first for heavy aggregations; ORM for simple CRUD elsewhere. Heavy
aggregations that involve TZ semantics (hour/day bucketing, streaks, gaps)
are deliberately NOT done in SQL — see ADR-01. Python-side bucketing via
`app.kpis.time_local` is the canonical path.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session


def _as_datetime(value) -> datetime:
    """Coerce SQLite's raw text columns back to datetime.

    Python 3.12+ deprecated sqlite3's default datetime adapter/converter, so
    raw SELECT via SQLAlchemy's text() returns strings. The ORM layer handles
    this via declared column types, but we're bypassing it for aggregation
    queries — parse manually here.
    """
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        return datetime.fromisoformat(value)
    raise TypeError(f"expected datetime or str, got {type(value).__name__}")


def fetch_completed_entries_in_range(
    db: Session,
    *,
    user_id: int,
    project_id: int | None,
    from_utc_naive: datetime,
    to_utc_naive: datetime,
) -> list[tuple[int, datetime, datetime]]:
    """Return (project_id, start_time, end_time) tuples for entries whose
    start_time ∈ [from_utc_naive, to_utc_naive). Skips active (end_time IS NULL)
    sessions — downstream calculators cannot reason about unfinished work."""
    sql = (
        "SELECT project_id, start_time, end_time "
        "FROM time_entries "
        "WHERE user_id = :user_id "
        "  AND end_time IS NOT NULL "
        "  AND start_time >= :from_ts "
        "  AND start_time < :to_ts"
    )
    params: dict = {
        "user_id": user_id,
        "from_ts": from_utc_naive.isoformat(sep=" "),
        "to_ts": to_utc_naive.isoformat(sep=" "),
    }
    if project_id is not None:
        sql += " AND project_id = :project_id"
        params["project_id"] = project_id
    rows = db.execute(text(sql), params).fetchall()
    return [(r[0], _as_datetime(r[1]), _as_datetime(r[2])) for r in rows]


def fetch_entry_starts_in_range(
    db: Session,
    *,
    user_id: int,
    project_id: int | None,
    from_utc_naive: datetime,
    to_utc_naive: datetime,
) -> list[tuple[int, datetime, str]]:
    """Return (project_id, start_time, task) for ALL entries (active or not)
    in [from, to). Used for consistency/day-bucket calculations that must
    count a day as active even before the session closes."""
    sql = (
        "SELECT project_id, start_time, task "
        "FROM time_entries "
        "WHERE user_id = :user_id "
        "  AND start_time >= :from_ts "
        "  AND start_time < :to_ts"
    )
    params: dict = {
        "user_id": user_id,
        "from_ts": from_utc_naive.isoformat(sep=" "),
        "to_ts": to_utc_naive.isoformat(sep=" "),
    }
    if project_id is not None:
        sql += " AND project_id = :project_id"
        params["project_id"] = project_id
    rows = db.execute(text(sql), params).fetchall()
    return [(r[0], _as_datetime(r[1]), r[2]) for r in rows]


def fetch_completed_entries_rich(
    db: Session,
    *,
    user_id: int,
    project_id: int | None,
    from_utc_naive: datetime,
    to_utc_naive: datetime,
) -> list[tuple[int, str, str, str, int, int | None]]:
    """Return (project_id, project_name, task, category, duration_min, estimated_minutes)
    for completed entries in [from, to). Joins projects for the name."""
    sql = (
        "SELECT te.project_id, p.name, te.task, te.category, "
        "       te.start_time, te.end_time, te.estimated_minutes "
        "FROM time_entries te "
        "JOIN projects p ON p.id = te.project_id "
        "WHERE te.user_id = :user_id "
        "  AND te.end_time IS NOT NULL "
        "  AND te.start_time >= :from_ts "
        "  AND te.start_time < :to_ts"
    )
    params: dict = {
        "user_id": user_id,
        "from_ts": from_utc_naive.isoformat(sep=" "),
        "to_ts": to_utc_naive.isoformat(sep=" "),
    }
    if project_id is not None:
        sql += " AND te.project_id = :project_id"
        params["project_id"] = project_id
    rows = db.execute(text(sql), params).fetchall()
    out: list[tuple[int, str, str, str, int, int | None]] = []
    for r in rows:
        start_dt = _as_datetime(r[4])
        end_dt = _as_datetime(r[5])
        duration_min = int((end_dt - start_dt).total_seconds() // 60)
        out.append((r[0], r[1], r[2], r[3], duration_min, r[6]))
    return out


def fetch_latest_start_per_project(
    db: Session, *, user_id: int,
) -> dict[int, datetime]:
    """Return {project_id: latest start_time} across ALL entries for `user_id`.

    Includes projects whose last activity is outside the 30-day window —
    essential for days_since_last_activity + stale status detection."""
    sql = (
        "SELECT project_id, MAX(start_time) "
        "FROM time_entries "
        "WHERE user_id = :user_id "
        "GROUP BY project_id"
    )
    rows = db.execute(text(sql), {"user_id": user_id}).fetchall()
    return {r[0]: _as_datetime(r[1]) for r in rows if r[1] is not None}


def fetch_all_entry_starts(db: Session, *, user_id: int) -> list[datetime]:
    """Return all start_time values for this user, unfiltered by range.

    Used by streak calculators which must consider the full history."""
    rows = db.execute(
        text("SELECT start_time FROM time_entries WHERE user_id = :uid"),
        {"uid": user_id},
    ).fetchall()
    return [_as_datetime(r[0]) for r in rows]


def fetch_completed_with_project_name(
    db: Session,
    *,
    user_id: int,
    project_id: int | None,
    from_utc_naive: datetime,
    to_utc_naive: datetime,
) -> list[tuple[str, datetime, datetime]]:
    """Return (project_name, start_time, end_time) for completed entries in
    [from, to). Used by patterns for median-gap per project."""
    sql = (
        "SELECT p.name, te.start_time, te.end_time "
        "FROM time_entries te "
        "JOIN projects p ON p.id = te.project_id "
        "WHERE te.user_id = :user_id "
        "  AND te.end_time IS NOT NULL "
        "  AND te.start_time >= :from_ts "
        "  AND te.start_time < :to_ts"
    )
    params: dict = {
        "user_id": user_id,
        "from_ts": from_utc_naive.isoformat(sep=" "),
        "to_ts": to_utc_naive.isoformat(sep=" "),
    }
    if project_id is not None:
        sql += " AND te.project_id = :project_id"
        params["project_id"] = project_id
    rows = db.execute(text(sql), params).fetchall()
    return [(r[0], _as_datetime(r[1]), _as_datetime(r[2])) for r in rows]
