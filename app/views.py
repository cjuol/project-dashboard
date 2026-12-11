from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.models import Project, TimeEntry, User
from app.time_utils import day_bounds, overlap_minutes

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


def _as_utc_iso(value: datetime) -> str:
    aware = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
    return aware.isoformat()


def _fmt_dt(value: datetime | None) -> Markup | str:
    if value is None:
        return "—"
    iso = _as_utc_iso(value)
    fallback = value.strftime("%Y-%m-%d %H:%M")
    return Markup(f'<time datetime="{iso}" class="local-time">{fallback}</time>')


def _fmt_date(value: datetime | None) -> Markup | str:
    if value is None:
        return "—"
    iso = _as_utc_iso(value)
    fallback = value.strftime("%Y-%m-%d")
    return Markup(f'<time datetime="{iso}" class="local-date">{fallback}</time>')


templates.env.filters["hours"] = _fmt_hours
templates.env.filters["dt"] = _fmt_dt
templates.env.filters["dt_date"] = _fmt_date


def _sidebar_projects(db: Session, user: User, active_project_id: int | None = None) -> list[dict]:
    q = db.query(Project)
    if not user.is_admin:
        q = q.filter(Project.user_id == user.id)
    items = q.order_by(Project.updated_at.desc()).limit(50).all()
    return [
        {
            "id": p.id,
            "name": p.name,
            "status": p.status.value,
            "is_current": p.id == active_project_id,
        }
        for p in items
    ]


@router.get("/", response_class=HTMLResponse)
def dashboard(
    request: Request,
    db: Session = Depends(get_db),
):
    all_ = bool(request.query_params.get("all"))
    user = get_current_user(request, db)
    if user is None:
        return RedirectResponse("/login", status_code=303)

    now = _now()
    today_start, week_start, month_start = day_bounds(now)

    global_view = user.is_admin and all_

    pq = db.query(Project)
    eq = db.query(TimeEntry)
    if not global_view:
        pq = pq.filter(Project.user_id == user.id)
        eq = eq.filter(TimeEntry.user_id == user.id)

    projects = pq.order_by(Project.updated_at.desc()).all()
    entries = eq.all()

    today = week = month = 0
    per_project_total: dict[int, int] = defaultdict(int)
    per_project_week: dict[int, int] = defaultdict(int)
    per_project_last: dict[int, datetime] = {}

    for entry in entries:
        minutes = _entry_minutes(entry, now)
        per_project_total[entry.project_id] += minutes
        today += overlap_minutes(entry.start_time, entry.end_time, today_start, now)
        week_min = overlap_minutes(entry.start_time, entry.end_time, week_start, now)
        week += week_min
        per_project_week[entry.project_id] += week_min
        month += overlap_minutes(entry.start_time, entry.end_time, month_start, now)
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

    project_by_id = {p.id: p for p in projects}

    week_bars_src = sorted(
        [(pid, mins) for pid, mins in per_project_week.items() if pid in project_by_id],
        key=lambda kv: kv[1],
        reverse=True,
    )[:6]
    max_week = week_bars_src[0][1] if week_bars_src else 0
    kpi_week_bars = [
        {
            "id": pid,
            "name": project_by_id[pid].name,
            "minutes": mins,
            "pct": int(mins * 100 / max_week) if max_week else 0,
        }
        for pid, mins in week_bars_src
    ]

    status_split = {"active": 0, "paused": 0, "archived": 0}
    for p in projects:
        status_split[p.status.value] = status_split.get(p.status.value, 0) + 1

    stale_cutoff = now - timedelta(days=14)
    stale_count = sum(
        1
        for p in projects
        if p.status.value == "active"
        and (per_project_last.get(p.id) is None or per_project_last[p.id] < stale_cutoff)
    )

    active_entries = (
        db.query(TimeEntry)
        .filter(TimeEntry.end_time.is_(None), TimeEntry.user_id == user.id)
        .order_by(TimeEntry.start_time.desc())
        .all()
    )
    active_payload = []
    for a in active_entries:
        ap = project_by_id.get(a.project_id) or db.get(Project, a.project_id)
        active_payload.append({
            "id": a.id,
            "project_id": a.project_id,
            "project_name": ap.name if ap else "?",
            "task": a.task,
            "start_time": a.start_time.isoformat(),
        })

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
            "kpi_week_bars": kpi_week_bars,
            "status_split": status_split,
            "stale_count": stale_count,
            "active": active_payload,
            "user": user,
            "global_view": global_view,
            "sidebar_projects": _sidebar_projects(db, user),
        },
    )


@router.get("/projects/{project_id}", response_class=HTMLResponse)
def project_detail(
    project_id: int, request: Request, db: Session = Depends(get_db)
):
    user = get_current_user(request, db)
    if user is None:
        return RedirectResponse("/login", status_code=303)

    project = db.get(Project, project_id)
    if project is None or (project.user_id != user.id and not user.is_admin):
        raise HTTPException(status_code=404, detail="Project not found")

    now = _now()
    _, week_start, _ = day_bounds(now)
    eq = db.query(TimeEntry).filter(TimeEntry.project_id == project_id)
    if not user.is_admin:
        eq = eq.filter(TimeEntry.user_id == user.id)
    entries = eq.order_by(TimeEntry.start_time.desc()).all()

    total = week = 0
    by_task: dict[str, int] = defaultdict(int)
    entry_rows = []
    for entry in entries:
        minutes = _entry_minutes(entry, now)
        total += minutes
        week += overlap_minutes(entry.start_time, entry.end_time, week_start, now)
        by_task[entry.task] += minutes
        entry_rows.append(
            {
                "id": entry.id,
                "project_id": project_id,
                "task": entry.task,
                "note": entry.note,
                "start_time": entry.start_time,
                "end_time": entry.end_time,
                "duration": _entry_minutes(entry, now) if entry.end_time else None,
            }
        )

    top_tasks = sorted(by_task.items(), key=lambda kv: kv[1], reverse=True)[:5]

    actives_all = (
        db.query(TimeEntry)
        .filter(TimeEntry.end_time.is_(None), TimeEntry.user_id == user.id)
        .order_by(TimeEntry.start_time.desc())
        .all()
    )
    active_payload = [
        {
            "id": a.id,
            "project_id": a.project_id,
            "project_name": project.name if a.project_id == project_id else "?",
            "task": a.task,
            "start_time": a.start_time.isoformat(),
        }
        for a in actives_all
    ]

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
            "user": user,
            "sidebar_projects": _sidebar_projects(db, user, active_project_id=project_id),
        },
    )


@router.get("/kpis", response_class=HTMLResponse)
def kpis_page(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    pq = db.query(Project).filter(Project.user_id == user.id).order_by(Project.name)
    projects = [{"id": p.id, "name": p.name} for p in pq.all()]
    return templates.TemplateResponse(
        request,
        "kpis.html",
        {
            "user": user,
            "projects": projects,
            "sidebar_projects": _sidebar_projects(db, user),
        },
    )


@router.get("/admin/users", response_class=HTMLResponse)
def admin_users_page(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin only")

    rows = db.query(User).order_by(User.id).all()
    project_counts = dict(
        db.query(Project.user_id, func.count(Project.id))
        .group_by(Project.user_id)
        .all()
    )
    entry_counts = dict(
        db.query(TimeEntry.user_id, func.count(TimeEntry.id))
        .group_by(TimeEntry.user_id)
        .all()
    )

    users_view = [
        {
            "id": u.id,
            "username": u.username,
            "email": u.email,
            "is_admin": u.is_admin,
            "is_self": u.id == user.id,
            "created_at": u.created_at,
            "project_count": project_counts.get(u.id, 0),
            "entry_count": entry_counts.get(u.id, 0),
        }
        for u in rows
    ]

    return templates.TemplateResponse(
        request,
        "admin_users.html",
        {
            "user": user,
            "users": users_view,
            "active": None,
            "sidebar_projects": _sidebar_projects(db, user),
            "sidebar_active": "users",
        },
    )
