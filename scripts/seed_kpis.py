#!/usr/bin/env python3
"""Seed realistic-looking data for KPI demos and perf checks.

Creates 5 fixed projects and ~500-700 time entries spread across the last
90 days with weekday/weekend bias, weighted hour-of-day distribution, three
session-length buckets (abandoned / regular / focus), weighted categories,
and ~30% coverage of estimated_minutes. Assumes the `category` and
`estimated_minutes` columns already exist (run migrate_add_kpis_fields.py
first — lifespan hook handles this automatically in Docker).

Usage:
    DATABASE_URL=sqlite:////app/data/dashboard.db \\
    python scripts/seed_kpis.py [--user <username>] [--reset]

`--reset` removes the 5 seed-owned projects (and their entries via cascade)
before re-creating them. Does NOT touch other projects or users.
"""
from __future__ import annotations

import argparse
import os
import random
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.models import Project, ProjectStatus, TimeEntry, TimeEntryCategory, User


SEED_PROJECT_NAMES = (
    "irontrack-api",
    "training-tracker-app",
    "chess-trainer",
    "obsidian-tools",
    "project-dashboard",
)

CATEGORY_WEIGHTS = {
    TimeEntryCategory.backend: 30,
    TimeEntryCategory.frontend: 20,
    TimeEntryCategory.debug: 15,
    TimeEntryCategory.testing: 10,
    TimeEntryCategory.refactor: 8,
    TimeEntryCategory.docs: 7,
    TimeEntryCategory.devops: 5,
    TimeEntryCategory.research: 3,
    TimeEntryCategory.meetings: 1,
    TimeEntryCategory.other: 1,
}

HOUR_BUCKETS = [
    ("morning", range(6, 12), 25),
    ("afternoon", range(12, 18), 40),
    ("evening", range(18, 23), 30),
    ("night", list(range(23, 24)) + list(range(0, 6)), 5),
]

DURATION_BUCKETS = [
    ("abandoned", (3, 9), 15),
    ("regular", (10, 44), 35),
    ("focus", (45, 180), 50),
]


def _weighted_choice(pairs):
    total = sum(w for _, w in pairs)
    pick = random.uniform(0, total)
    running = 0
    for value, weight in pairs:
        running += weight
        if pick <= running:
            return value
    return pairs[-1][0]


def _pick_hour() -> int:
    bucket_name = _weighted_choice([(name, weight) for name, _, weight in HOUR_BUCKETS])
    hours = next(hours for name, hours, _ in HOUR_BUCKETS if name == bucket_name)
    return random.choice(list(hours))


def _pick_duration() -> int:
    bucket_name = _weighted_choice([(name, weight) for name, _, weight in DURATION_BUCKETS])
    low, high = next(rng for name, rng, _ in DURATION_BUCKETS if name == bucket_name)
    return random.randint(low, high)


def _pick_category() -> TimeEntryCategory:
    return _weighted_choice(list(CATEGORY_WEIGHTS.items()))


def _task_for_category(cat: TimeEntryCategory) -> str:
    pool = {
        TimeEntryCategory.backend:  ("add api endpoint", "optimise sql query", "model refactor", "db migration"),
        TimeEntryCategory.frontend: ("css polish", "new alpine component", "template cleanup", "ui tweaks"),
        TimeEntryCategory.debug:    ("fix flaky bug", "resolve crash", "reproduce error", "investigate regression"),
        TimeEntryCategory.testing:  ("write pytest cases", "improve coverage", "flaky test fix", "add integration test"),
        TimeEntryCategory.docs:     ("update readme", "write docs page", "edit changelog", "document endpoint"),
        TimeEntryCategory.devops:   ("docker tune", "deploy staging", "ci pipeline fix", "secrets rotation"),
        TimeEntryCategory.refactor: ("cleanup helper", "refactor module", "simplify flow", "rename symbols"),
        TimeEntryCategory.meetings: ("team sync call", "planning meeting", "1:1", "standup"),
        TimeEntryCategory.research: ("spike new lib", "read paper", "benchmark options", "architecture sketch"),
        TimeEntryCategory.other:    ("misc chore", "context switching", "housekeeping"),
    }
    return random.choice(pool[cat])


def _ensure_owner(db: Session, username: str | None) -> User:
    if username:
        user = db.query(User).filter(User.username == username).one_or_none()
        if user is None:
            raise SystemExit(f"user '{username}' not found")
        return user
    user = db.query(User).filter(User.is_admin.is_(True)).first()
    if user is None:
        raise SystemExit("no admin user present; run lifespan migrations first")
    return user


def _reset_seed_projects(db: Session, owner: User) -> int:
    projects = (
        db.query(Project)
        .filter(Project.user_id == owner.id, Project.name.in_(SEED_PROJECT_NAMES))
        .all()
    )
    for p in projects:
        db.delete(p)
    db.commit()
    return len(projects)


def _ensure_projects(db: Session, owner: User) -> list[Project]:
    existing = {
        p.name: p
        for p in db.query(Project).filter(Project.name.in_(SEED_PROJECT_NAMES)).all()
    }
    out: list[Project] = []
    for name in SEED_PROJECT_NAMES:
        p = existing.get(name)
        if p is None:
            p = Project(
                user_id=owner.id,
                name=name,
                description=f"[seeded] {name}",
                stack="Python / FastAPI",
                status=ProjectStatus.active,
            )
            db.add(p)
            db.commit()
            db.refresh(p)
        out.append(p)
    return out


def seed(db: Session, *, owner: User, days: int = 90) -> Counter:
    projects = _ensure_projects(db, owner)
    now_local = datetime.now(timezone.utc)
    summary: Counter = Counter()

    for day_offset in range(days):
        day_start = (now_local - timedelta(days=day_offset)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        is_weekend = day_start.weekday() >= 5
        if random.random() > (0.4 if is_weekend else 0.7):
            continue
        sessions_today = max(1, min(5, int(random.gauss(2.0, 1.0))))
        for _ in range(sessions_today):
            project = random.choice(projects)
            category = _pick_category()
            duration = _pick_duration()
            hour = _pick_hour()
            minute = random.randint(0, 59)
            start = day_start.replace(hour=hour, minute=minute)
            end = start + timedelta(minutes=duration)
            estimated = None
            if random.random() < 0.30:
                # ±30% gaussian deviation around actual
                estimated = max(1, int(random.gauss(duration, 0.3 * duration)))
            entry = TimeEntry(
                user_id=owner.id,
                project_id=project.id,
                task=_task_for_category(category),
                note="[seeded]",
                start_time=start.replace(tzinfo=None),
                end_time=end.replace(tzinfo=None),
                category=category,
                estimated_minutes=estimated,
            )
            db.add(entry)
            summary[category.value] += 1
    db.commit()
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user", help="owner username (defaults to first admin)")
    parser.add_argument("--reset", action="store_true",
                        help="drop the 5 seed projects (cascade) before seeding")
    parser.add_argument("--days", type=int, default=90,
                        help="history span in days (default 90)")
    parser.add_argument("--seed", type=int, default=None,
                        help="random seed for reproducibility")
    args = parser.parse_args()

    if args.seed is not None:
        random.seed(args.seed)

    db_url = os.getenv("DATABASE_URL", "sqlite:////app/data/dashboard.db")
    engine = create_engine(db_url)
    SessionMaker = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = SessionMaker()
    try:
        owner = _ensure_owner(db, args.user)
        if args.reset:
            dropped = _reset_seed_projects(db, owner)
            print(f"seed_kpis: reset — dropped {dropped} seed project(s)")
        summary = seed(db, owner=owner, days=args.days)
    finally:
        db.close()
        engine.dispose()

    total = sum(summary.values())
    print(f"seed_kpis: inserted {total} entries across {len(SEED_PROJECT_NAMES)} projects")
    for cat, count in sorted(summary.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"  {cat:<10} {count}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
