from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session


def _to_naive_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        raise ValueError("datetimes must be tz-aware")
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def make_user(
    db: Session,
    *,
    username: str | None = None,
    email: str | None = None,
    is_admin: bool = False,
    api_token: str | None = None,
):
    from app.auth import hash_password
    from app.models import User

    uname = username or f"user-{secrets.token_hex(4)}"
    user = User(
        username=uname,
        email=email or f"{uname}@test.local",
        password_hash=hash_password("test-password"),
        api_token=api_token or secrets.token_urlsafe(32),
        is_admin=is_admin,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def make_project(
    db: Session,
    user,
    *,
    name: str | None = None,
    description: str | None = None,
    stack: str | None = None,
    status=None,
):
    from app.models import Project, ProjectStatus

    proj = Project(
        user_id=user.id,
        name=name or f"proj-{secrets.token_hex(4)}",
        description=description,
        stack=stack,
        status=status or ProjectStatus.active,
    )
    db.add(proj)
    db.commit()
    db.refresh(proj)
    return proj


def make_entry(
    db: Session,
    project,
    user,
    *,
    task: str = "work",
    note: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    category: str = "other",
    estimated_minutes: int | None = None,
):
    """Create a TimeEntry.

    Requires tz-aware datetimes when `start` / `end` are provided; naive inputs
    raise ValueError. Stored as naive UTC to match the existing model schema.

    `category` is persisted as a string; validation happens at the ORM/DB
    level via the TimeEntryCategory enum. `estimated_minutes` is optional.
    """
    from app.models import TimeEntry, TimeEntryCategory

    if start is None:
        start = datetime.now(timezone.utc)
    if end is None:
        end = start + timedelta(minutes=30)

    start_utc = _to_naive_utc(start)
    end_utc = _to_naive_utc(end) if end is not None else None

    cat = category if isinstance(category, TimeEntryCategory) else TimeEntryCategory(category)

    entry = TimeEntry(
        user_id=user.id,
        project_id=project.id,
        task=task,
        note=note,
        start_time=start_utc,
        end_time=end_utc,
        category=cat,
        estimated_minutes=estimated_minutes,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry
