"""Projects-health calculator: per-project activity signals over the last 30 days."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.kpis.queries import (
    fetch_completed_entries_in_range,
    fetch_entry_starts_in_range,
    fetch_latest_start_per_project,
)
from app.kpis.schemas import ProjectHealthItem, ProjectHealthStatus
from app.kpis.time_local import iter_local_days, to_local_date
from app.models import Project


def _status_from_days(days: int | None) -> ProjectHealthStatus:
    if days is None:
        return ProjectHealthStatus.stale
    if days <= 7:
        return ProjectHealthStatus.active
    if days <= 30:
        return ProjectHealthStatus.warming
    return ProjectHealthStatus.stale


def projects_health(
    db: Session, *, user_id: int, tz: ZoneInfo,
) -> list[ProjectHealthItem]:
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    now_local_date = to_local_date(now_utc, tz)
    window_30_from = now_utc - timedelta(days=30)
    window_7_from = now_utc - timedelta(days=7)

    projects: list[Project] = (
        db.query(Project).filter(Project.user_id == user_id).all()
    )
    latest_per_project = fetch_latest_start_per_project(db, user_id=user_id)

    completed_30d = fetch_completed_entries_in_range(
        db,
        user_id=user_id,
        project_id=None,
        from_utc_naive=window_30_from,
        to_utc_naive=now_utc,
    )
    minutes_by_project: dict[int, int] = {}
    for pid, start, end in completed_30d:
        minutes_by_project[pid] = minutes_by_project.get(pid, 0) + int(
            (end - start).total_seconds() // 60
        )

    starts_30d = fetch_entry_starts_in_range(
        db,
        user_id=user_id,
        project_id=None,
        from_utc_naive=window_30_from,
        to_utc_naive=now_utc,
    )
    tasks_by_project: dict[int, set[str]] = {}
    days_by_project: dict[int, set] = {}
    for pid, start, task in starts_30d:
        tasks_by_project.setdefault(pid, set()).add(task)
        days_by_project.setdefault(pid, set()).add(to_local_date(start, tz))

    # Consistency windows anchored on TODAY (DST-safe via iter_local_days).
    last_30_days_set = set(
        iter_local_days(now_utc - timedelta(days=29), now_utc, tz)
    )
    last_7_days_set = set(
        iter_local_days(now_utc - timedelta(days=6), now_utc, tz)
    )

    total_minutes_all = sum(minutes_by_project.values())

    items: list[ProjectHealthItem] = []
    for p in projects:
        latest_start = latest_per_project.get(p.id)
        if latest_start is None:
            days_since: int | None = None
        else:
            days_since = (now_local_date - to_local_date(latest_start, tz)).days

        project_days = days_by_project.get(p.id, set())
        project_minutes_30d = minutes_by_project.get(p.id, 0)
        items.append(
            ProjectHealthItem(
                project_id=p.id,
                project_name=p.name,
                days_since_last_activity=days_since,
                total_minutes_last_30d=project_minutes_30d,
                percentage_of_total_last_30d=(
                    project_minutes_30d / total_minutes_all
                    if total_minutes_all > 0
                    else 0.0
                ),
                distinct_tasks_last_30d=len(tasks_by_project.get(p.id, set())),
                consistency_last_7d=len(project_days & last_7_days_set),
                consistency_last_30d=len(project_days & last_30_days_set),
                status=_status_from_days(days_since),
            )
        )

    # Sort by days_since_last_activity ASC; None (never active) last.
    items.sort(
        key=lambda it: (
            it.days_since_last_activity is None,
            it.days_since_last_activity if it.days_since_last_activity is not None else 0,
        )
    )
    return items
