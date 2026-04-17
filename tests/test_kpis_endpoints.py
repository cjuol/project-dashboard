from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from tests.factories import make_entry, make_project

TZ = ZoneInfo("Europe/Madrid")


def test_productivity_endpoint_happy_path(client, auth_user, db):
    project = make_project(db, auth_user)
    start = datetime(2026, 4, 10, 10, 0, tzinfo=TZ)
    make_entry(db, project, auth_user, start=start, end=start + timedelta(minutes=60))

    resp = client.get(
        "/api/kpis/productivity",
        params={
            "from": "2026-04-10T00:00:00",
            "to": "2026-04-11T00:00:00",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total_sessions"] == 1
    assert body["total_minutes"] == 60
    assert body["focus_ratio"] == 1.0
    assert body["abandoned_ratio"] == 0.0
    assert body["regular_ratio"] == 0.0
    assert body["hour_distribution"]["morning"] == 60


def test_productivity_endpoint_empty_range_returns_zeros(client):
    resp = client.get(
        "/api/kpis/productivity",
        params={"from": "2020-01-01T00:00:00", "to": "2020-01-02T00:00:00"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_sessions"] == 0
    assert body["best_hour_of_day"] is None


def test_productivity_endpoint_project_scope(client, auth_user, db):
    p1 = make_project(db, auth_user, name="alpha")
    p2 = make_project(db, auth_user, name="beta")
    start = datetime(2026, 4, 10, 10, 0, tzinfo=TZ)
    make_entry(db, p1, auth_user, start=start, end=start + timedelta(minutes=30))
    make_entry(db, p2, auth_user, start=start, end=start + timedelta(minutes=90))

    resp = client.get(
        "/api/kpis/productivity",
        params={
            "project_id": p1.id,
            "from": "2026-04-10T00:00:00",
            "to": "2026-04-11T00:00:00",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_sessions"] == 1
    assert body["total_minutes"] == 30


def test_productivity_endpoint_unauthenticated_is_rejected(db):
    from app.database import get_db as real_get_db
    from app.main import app

    def _override_get_db():
        yield db

    app.dependency_overrides[real_get_db] = _override_get_db
    c = TestClient(app)
    try:
        resp = c.get("/api/kpis/productivity")
        assert resp.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_projects_health_endpoint_happy_path(client, auth_user, db):
    p = make_project(db, auth_user, name="alpha")
    start = datetime.now(timezone.utc) - timedelta(days=2)
    make_entry(db, p, auth_user, start=start, end=start + timedelta(minutes=60))

    resp = client.get("/api/kpis/projects-health")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert isinstance(body, list)
    assert len(body) == 1
    assert body[0]["project_name"] == "alpha"
    assert body[0]["status"] == "active"
    assert body[0]["total_minutes_last_30d"] == 60
    assert body[0]["percentage_of_total_last_30d"] == 1.0


def test_projects_health_endpoint_unauthenticated_is_rejected(db):
    from app.database import get_db as real_get_db
    from app.main import app

    def _override_get_db():
        yield db

    app.dependency_overrides[real_get_db] = _override_get_db
    c = TestClient(app)
    try:
        resp = c.get("/api/kpis/projects-health")
        assert resp.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_estimation_endpoint_happy_path(client, auth_user, db):
    project = make_project(db, auth_user, name="alpha")
    start = datetime.now(timezone.utc) - timedelta(days=2)
    make_entry(
        db, project, auth_user, task="build api",
        start=start, end=start + timedelta(minutes=90),
        category="backend", estimated_minutes=60,
    )

    resp = client.get(
        "/api/kpis/estimation",
        params={
            "from": (datetime.now(timezone.utc) - timedelta(days=7)).isoformat(),
            "to": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["avg_minutes_by_category"] == {"backend": 90.0}
    assert len(body["top_5_expensive_tasks"]) == 1
    assert body["top_5_expensive_tasks"][0]["task"] == "build api"
    assert body["top_5_expensive_tasks"][0]["project_name"] == "alpha"
    assert body["estimation_accuracy"]["entries_with_estimation"] == 1
    assert body["estimation_accuracy"]["avg_deviation_percent"] == 50.0


def test_estimation_endpoint_unauthenticated_is_rejected(db):
    from app.database import get_db as real_get_db
    from app.main import app

    def _override_get_db():
        yield db

    app.dependency_overrides[real_get_db] = _override_get_db
    c = TestClient(app)
    try:
        resp = c.get("/api/kpis/estimation")
        assert resp.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_patterns_endpoint_happy_path(client, auth_user, db):
    project = make_project(db, auth_user, name="alpha")
    start = datetime.now(timezone.utc) - timedelta(days=2)
    make_entry(db, project, auth_user, start=start, end=start + timedelta(minutes=60))

    resp = client.get(
        "/api/kpis/patterns",
        params={
            "from": (datetime.now(timezone.utc) - timedelta(days=7)).isoformat(),
            "to": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert isinstance(body["heatmap"], list)
    assert body["days_worked_last_30d"] >= 1
    assert "longest_streak_days" in body
    assert "current_streak_days" in body


def test_patterns_endpoint_unauthenticated_is_rejected(db):
    from app.database import get_db as real_get_db
    from app.main import app

    def _override_get_db():
        yield db

    app.dependency_overrides[real_get_db] = _override_get_db
    c = TestClient(app)
    try:
        resp = c.get("/api/kpis/patterns")
        assert resp.status_code == 401
    finally:
        app.dependency_overrides.clear()
