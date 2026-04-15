from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, TimeEntry
from app.schemas import (
    DailyBreakdown,
    OverviewStats,
    ProjectOverview,
    ProjectStats,
    TaskBreakdown,
    TimeEntryCreate,
    TimeEntryRead,
    TimeEntryStart,
    TimeEntryStop,
    TimeEntryUpdate,
)

router = APIRouter(tags=["time_entries"])


def _get_project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _get_entry_or_404(db: Session, project_id: int, entry_id: int) -> TimeEntry:
    entry = db.get(TimeEntry, entry_id)
    if entry is None or entry.project_id != project_id:
        raise HTTPException(status_code=404, detail="Time entry not found")
    return entry


def _active_entry(db: Session) -> TimeEntry | None:
    return db.scalars(select(TimeEntry).where(TimeEntry.end_time.is_(None))).first()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.get("/api/projects/{project_id}/entries", response_model=list[TimeEntryRead])
def list_entries(
    project_id: int,
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    _get_project_or_404(db, project_id)
    query = db.query(TimeEntry).filter(TimeEntry.project_id == project_id)
    if since is not None:
        query = query.filter(TimeEntry.start_time >= since)
    if until is not None:
        query = query.filter(TimeEntry.start_time <= until)
    return query.order_by(TimeEntry.start_time.desc()).offset(offset).limit(limit).all()


@router.post(
    "/api/projects/{project_id}/entries",
    response_model=TimeEntryRead,
    status_code=status.HTTP_201_CREATED,
)
def create_entry(
    project_id: int, payload: TimeEntryCreate, db: Session = Depends(get_db)
):
    _get_project_or_404(db, project_id)
    if payload.end_time is not None and payload.end_time < payload.start_time:
        raise HTTPException(status_code=400, detail="end_time before start_time")
    entry = TimeEntry(project_id=project_id, **payload.model_dump())
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.put(
    "/api/projects/{project_id}/entries/{entry_id}", response_model=TimeEntryRead
)
def update_entry(
    project_id: int,
    entry_id: int,
    payload: TimeEntryUpdate,
    db: Session = Depends(get_db),
):
    entry = _get_entry_or_404(db, project_id, entry_id)
    data = payload.model_dump(exclude_unset=True)
    for key, value in data.items():
        setattr(entry, key, value)
    if entry.end_time is not None and entry.end_time < entry.start_time:
        db.rollback()
        raise HTTPException(status_code=400, detail="end_time before start_time")
    db.commit()
    db.refresh(entry)
    return entry


@router.delete(
    "/api/projects/{project_id}/entries/{entry_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_entry(project_id: int, entry_id: int, db: Session = Depends(get_db)):
    entry = _get_entry_or_404(db, project_id, entry_id)
    db.delete(entry)
    db.commit()


@router.post(
    "/api/projects/{project_id}/entries/start",
    response_model=TimeEntryRead,
    status_code=status.HTTP_201_CREATED,
)
def start_entry(
    project_id: int, payload: TimeEntryStart, db: Session = Depends(get_db)
):
    _get_project_or_404(db, project_id)
    if _active_entry(db) is not None:
        raise HTTPException(status_code=409, detail="An active session already exists")
    entry = TimeEntry(
        project_id=project_id,
        task=payload.task,
        note=payload.note,
        start_time=_now(),
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.post("/api/entries/active/stop", response_model=TimeEntryRead)
def stop_active_entry(payload: TimeEntryStop, db: Session = Depends(get_db)):
    entry = _active_entry(db)
    if entry is None:
        raise HTTPException(status_code=404, detail="No active session")
    entry.end_time = _now()
    if payload.note is not None:
        entry.note = payload.note
    db.commit()
    db.refresh(entry)
    return entry


@router.get("/api/entries/active", response_model=TimeEntryRead | None)
def get_active_entry(db: Session = Depends(get_db)):
    return _active_entry(db)


def _entry_minutes(entry: TimeEntry, cutoff: datetime) -> int:
    end = entry.end_time or cutoff
    delta = end - entry.start_time
    return max(0, int(delta.total_seconds() // 60))


@router.get("/api/projects/{project_id}/stats", response_model=ProjectStats)
def project_stats(project_id: int, db: Session = Depends(get_db)):
    _get_project_or_404(db, project_id)
    now = _now()
    week_start = now - timedelta(days=7)

    entries = (
        db.query(TimeEntry).filter(TimeEntry.project_id == project_id).all()
    )

    total = 0
    week = 0
    by_task: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    by_day: dict[str, int] = defaultdict(int)

    for entry in entries:
        minutes = _entry_minutes(entry, now)
        total += minutes
        if entry.start_time >= week_start:
            week += minutes
        by_task[entry.task][0] += minutes
        by_task[entry.task][1] += 1
        day_key = entry.start_time.date().isoformat()
        by_day[day_key] += minutes

    top_tasks = sorted(
        (
            TaskBreakdown(task=task, minutes=mins, entries=count)
            for task, (mins, count) in by_task.items()
        ),
        key=lambda t: t.minutes,
        reverse=True,
    )[:5]

    daily = [
        DailyBreakdown(day=day, minutes=mins)
        for day, mins in sorted(by_day.items())
    ]

    return ProjectStats(
        project_id=project_id,
        total_minutes=total,
        week_minutes=week,
        entries_count=len(entries),
        top_tasks=top_tasks,
        by_day=daily,
    )


@router.get("/api/stats/overview", response_model=OverviewStats)
def overview_stats(db: Session = Depends(get_db)):
    now = _now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=today_start.weekday())
    month_start = today_start.replace(day=1)

    projects = db.query(Project).all()
    entries = db.query(TimeEntry).all()

    today = 0
    week = 0
    month = 0
    per_project_total: dict[int, int] = defaultdict(int)
    per_project_last: dict[int, datetime] = {}

    for entry in entries:
        minutes = _entry_minutes(entry, now)
        per_project_total[entry.project_id] += minutes
        if entry.start_time >= today_start:
            today += minutes
        if entry.start_time >= week_start:
            week += minutes
        if entry.start_time >= month_start:
            month += minutes
        last = per_project_last.get(entry.project_id)
        ref = entry.end_time or entry.start_time
        if last is None or ref > last:
            per_project_last[entry.project_id] = ref

    project_views = [
        ProjectOverview(
            id=p.id,
            name=p.name,
            status=p.status,
            total_minutes=per_project_total.get(p.id, 0),
            last_activity=per_project_last.get(p.id),
        )
        for p in projects
    ]

    active_count = sum(1 for p in projects if p.status.value == "active")

    return OverviewStats(
        today_minutes=today,
        week_minutes=week,
        month_minutes=month,
        active_projects=active_count,
        total_projects=len(projects),
        projects=project_views,
    )
