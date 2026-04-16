"""Seed/reset demo user with sample projects and time entries.

Usage:
    python -m scripts.seed_demo            # ensure demo exists (idempotent, no-op if present)
    python -m scripts.seed_demo --reset    # wipe demo user data and reseed
"""
from __future__ import annotations

import argparse
import os
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import hash_password, new_api_token
from app.database import Base, SessionLocal, engine
from app.models import Project, ProjectStatus, TimeEntry, User


DEMO_USERNAME = os.getenv("DEMO_USERNAME", "demo")
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "demo1234")

DEMO_PROJECTS: list[dict] = [
    {
        "name": "demo-api-pagos",
        "description": "API REST para integración con pasarela de pagos. Webhook idempotente + reintentos.",
        "stack": "FastAPI, PostgreSQL, Redis",
        "status": ProjectStatus.active,
    },
    {
        "name": "demo-landing-saas",
        "description": "Landing page para producto SaaS con captura de leads y A/B testing.",
        "stack": "Astro, Tailwind, Cloudflare Pages",
        "status": ProjectStatus.active,
    },
    {
        "name": "demo-refactor-legacy",
        "description": "Migración de módulo PHP 5 a Symfony 6 manteniendo compatibilidad de API.",
        "stack": "PHP, Symfony, MySQL, Docker",
        "status": ProjectStatus.active,
    },
    {
        "name": "demo-infra-k8s",
        "description": "Cluster k8s en Hetzner con Traefik, Prometheus y backups automáticos.",
        "stack": "Kubernetes, Terraform, Prometheus",
        "status": ProjectStatus.paused,
    },
]

TASK_POOL: dict[str, list[str]] = {
    "demo-api-pagos": [
        "Implementar endpoint webhook",
        "Añadir reintentos con backoff",
        "Validar firma HMAC",
        "Tests de integración Stripe",
        "Logs estructurados",
    ],
    "demo-landing-saas": [
        "Maquetar hero section",
        "Integrar formulario con Mailchimp",
        "Optimizar Lighthouse score",
        "Añadir A/B test CTA",
    ],
    "demo-refactor-legacy": [
        "Mapear endpoints legacy",
        "Escribir tests de regresión",
        "Migrar módulo de auth",
        "Revisar queries N+1",
        "Desplegar feature flag",
    ],
    "demo-infra-k8s": [
        "Configurar Traefik ingress",
        "Setup Prometheus scrape",
        "Automatizar backups con Velero",
    ],
}


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _delete_demo(db: Session) -> None:
    user = db.scalars(select(User).where(User.username == DEMO_USERNAME)).first()
    if user is None:
        return
    db.query(TimeEntry).filter(TimeEntry.user_id == user.id).delete(synchronize_session=False)
    db.query(Project).filter(Project.user_id == user.id).delete(synchronize_session=False)
    db.delete(user)
    db.commit()


def _create_demo_user(db: Session) -> User:
    user = User(
        username=DEMO_USERNAME,
        email=None,
        password_hash=hash_password(DEMO_PASSWORD),
        api_token=new_api_token(),
        is_admin=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _seed_projects(db: Session, user: User) -> list[Project]:
    projects: list[Project] = []
    for spec in DEMO_PROJECTS:
        project = Project(user_id=user.id, **spec)
        db.add(project)
        projects.append(project)
    db.commit()
    for p in projects:
        db.refresh(p)
    return projects


def _seed_entries(db: Session, user: User, projects: list[Project]) -> None:
    rng = random.Random(42)
    now = _now()
    for project in projects:
        tasks = TASK_POOL[project.name]
        num_entries = rng.randint(5, 9)
        for _ in range(num_entries):
            days_ago = rng.randint(0, 20)
            hour = rng.randint(9, 19)
            minute = rng.choice([0, 15, 30, 45])
            start = (now - timedelta(days=days_ago)).replace(
                hour=hour, minute=minute, second=0, microsecond=0
            )
            duration_min = rng.choice([20, 35, 45, 60, 75, 90, 120])
            end = start + timedelta(minutes=duration_min)
            if end > now:
                end = now - timedelta(minutes=5)
            entry = TimeEntry(
                user_id=user.id,
                project_id=project.id,
                task=rng.choice(tasks),
                note=None,
                start_time=start,
                end_time=end,
            )
            db.add(entry)
    db.commit()


def ensure_demo(db: Session) -> None:
    """Idempotent — creates demo user + seed data only if missing."""
    existing = db.scalars(select(User).where(User.username == DEMO_USERNAME)).first()
    if existing is not None:
        return
    user = _create_demo_user(db)
    projects = _seed_projects(db, user)
    _seed_entries(db, user, projects)


def reset_demo(db: Session) -> None:
    """Destructive — wipes demo user (cascade) and reseeds."""
    _delete_demo(db)
    user = _create_demo_user(db)
    projects = _seed_projects(db, user)
    _seed_entries(db, user, projects)


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed or reset demo user data")
    parser.add_argument("--reset", action="store_true", help="wipe and reseed")
    args = parser.parse_args()

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if args.reset:
            reset_demo(db)
            print(f"reset: user '{DEMO_USERNAME}' reseeded")
        else:
            ensure_demo(db)
            print(f"ensure: user '{DEMO_USERNAME}' present")
    finally:
        db.close()


if __name__ == "__main__":
    main()
