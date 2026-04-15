from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, TimeEntry

router = APIRouter(tags=["views"])

TEMPLATES_DIR = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _entry_minutes(entry: TimeEntry, cutoff: datetime) -> int:
    end = entry.end_time or cutoff
    delta = end - entry.start_time
    return max(0, int(delta.total_seconds() // 60))


def _fmt_hours(minutes: int) -> str:
    hours, mins = divmod(minutes, 60)
    return f"{hours:02d}:{mins:02d}"


def _fmt_dt(value: datetime | None) -> str:
    if value is None:
        return "—"
    return value.strftime("%Y-%m-%d %H:%M")


templates.env.filters["hours"] = _fmt_hours
templates.env.filters["dt"] = _fmt_dt


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    now = _now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=today_start.weekday())
    month_start = today_start.replace(day=1)

    projects = db.query(Project).order_by(Project.updated_at.desc()).all()
    entries = db.query(TimeEntry).all()

    today = week = month = 0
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
        ref = entry.end_time or entry.start_time
        last = per_project_last.get(entry.project_id)
        if last is None or ref > last:
            per_project_last[entry.project_id] = ref

    project_cards = [
        {
            "id": p.id,
            "name": p.name,
            "description": p.description,
            "stack": p.stack,
            "status": p.status.value,
            "total_minutes": per_project_total.get(p.id, 0),
            "last_activity": per_project_last.get(p.id),
        }
        for p in projects
    ]

    recent = (
        db.query(TimeEntry)
        .order_by(TimeEntry.start_time.desc())
        .limit(10)
        .all()
    )
    project_by_id = {p.id: p for p in projects}
    recent_rows = [
        {
            "id": e.id,
            "project_id": e.project_id,
            "project_name": project_by_id[e.project_id].name
            if e.project_id in project_by_id
            else "?",
            "task": e.task,
            "note": e.note,
            "start_time": e.start_time,
            "end_time": e.end_time,
            "duration": _entry_minutes(e, now) if e.end_time else None,
        }
        for e in recent
    ]

    active = db.scalars(
        select(TimeEntry).where(TimeEntry.end_time.is_(None))
    ).first()
    active_payload = None
    if active is not None:
        active_payload = {
            "id": active.id,
            "project_id": active.project_id,
            "project_name": project_by_id.get(active.project_id).name
            if project_by_id.get(active.project_id)
            else "?",
            "task": active.task,
            "start_time": active.start_time.isoformat(),
        }

    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "today_minutes": today,
            "week_minutes": week,
            "month_minutes": month,
            "active_projects": sum(
                1 for p in projects if p.status.value == "active"
            ),
            "total_projects": len(projects),
            "projects": project_cards,
            "recent": recent_rows,
            "active": active_payload,
        },
    )


@router.get("/projects/{project_id}", response_class=HTMLResponse)
def project_detail(
    project_id: int, request: Request, db: Session = Depends(get_db)
):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    now = _now()
    week_start = now - timedelta(days=7)
    entries = (
        db.query(TimeEntry)
        .filter(TimeEntry.project_id == project_id)
        .order_by(TimeEntry.start_time.desc())
        .all()
    )

    total = week = 0
    by_task: dict[str, int] = defaultdict(int)
    entry_rows = []
    for entry in entries:
        minutes = _entry_minutes(entry, now)
        total += minutes
        if entry.start_time >= week_start:
            week += minutes
        by_task[entry.task] += minutes
        entry_rows.append(
            {
                "id": entry.id,
                "task": entry.task,
                "note": entry.note,
                "start_time": entry.start_time,
                "end_time": entry.end_time,
                "duration": _entry_minutes(entry, now) if entry.end_time else None,
            }
        )

    top_tasks = sorted(by_task.items(), key=lambda kv: kv[1], reverse=True)[:5]

    active = db.scalars(
        select(TimeEntry).where(TimeEntry.end_time.is_(None))
    ).first()
    active_here = active is not None and active.project_id == project_id
    active_payload = None
    if active_here:
        active_payload = {
            "id": active.id,
            "task": active.task,
            "start_time": active.start_time.isoformat(),
        }

    return templates.TemplateResponse(
        request,
        "project.html",
        {
            "project": {
                "id": project.id,
                "name": project.name,
                "description": project.description,
                "stack": project.stack,
                "repo_url": project.repo_url,
                "status": project.status.value,
            },
            "stats": {
                "total_minutes": total,
                "week_minutes": week,
                "entries_count": len(entries),
                "top_tasks": [
                    {"task": task, "minutes": mins} for task, mins in top_tasks
                ],
            },
            "entries": entry_rows,
            "active": active_payload,
        },
    )
