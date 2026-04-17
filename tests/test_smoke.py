from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from tests.factories import make_entry, make_project, make_user


def test_factory_persists_tz_aware_entry(db):
    user = make_user(db)
    project = make_project(db, user)
    start = datetime.now(timezone.utc) - timedelta(hours=1)
    end = start + timedelta(minutes=45)
    entry = make_entry(db, project, user, task="smoke", start=start, end=end)

    from app.models import TimeEntry, TimeEntryCategory

    rows = db.query(TimeEntry).all()
    assert len(rows) == 1
    assert rows[0].id == entry.id
    assert rows[0].task == "smoke"
    assert rows[0].category == TimeEntryCategory.other
    assert rows[0].estimated_minutes is None


def test_factory_persists_category_and_estimate(db):
    user = make_user(db)
    project = make_project(db, user)
    entry = make_entry(
        db, project, user,
        task="add endpoint",
        category="backend",
        estimated_minutes=90,
    )

    from app.models import TimeEntry, TimeEntryCategory

    row = db.query(TimeEntry).filter_by(id=entry.id).one()
    assert row.category == TimeEntryCategory.backend
    assert row.estimated_minutes == 90


def test_db_is_isolated_between_tests(db):
    """Runs AFTER test_factory_persists_tz_aware_entry; the previous entry
    must not leak into this fresh in-memory DB."""
    from app.models import TimeEntry

    assert db.query(TimeEntry).count() == 0


def test_factory_rejects_naive_datetime(db):
    user = make_user(db)
    project = make_project(db, user)
    naive = datetime(2026, 4, 17, 10, 0, 0)
    with pytest.raises(ValueError, match="tz-aware"):
        make_entry(db, project, user, start=naive)


def test_frozen_time_works(frozen_time):
    target = datetime(2026, 4, 17, 10, 0, 0, tzinfo=timezone.utc)
    with frozen_time(target):
        now = datetime.now(timezone.utc)
        assert now == target


def test_authenticated_client_reaches_api(client, auth_user):
    resp = client.get("/api/stats/overview")
    assert resp.status_code == 200
    body = resp.json()
    assert body["today_minutes"] == 0
    assert body["total_projects"] == 0


def test_unauthenticated_client_is_rejected(db):
    from fastapi.testclient import TestClient

    from app.database import get_db as real_get_db
    from app.main import app

    def _override_get_db():
        yield db

    app.dependency_overrides[real_get_db] = _override_get_db
    c = TestClient(app)
    try:
        resp = c.get("/api/stats/overview")
        assert resp.status_code == 401
    finally:
        app.dependency_overrides.clear()
