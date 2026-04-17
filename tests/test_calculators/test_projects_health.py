from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.kpis.schemas import ProjectHealthStatus
from app.kpis.service import get_projects_health
from tests.factories import make_entry, make_project, make_user

TZ = ZoneInfo("Europe/Madrid")
NOW = datetime(2026, 4, 17, 10, 0, 0, tzinfo=timezone.utc)


def test_no_projects_returns_empty_list(db, frozen_time):
    user = make_user(db)
    with frozen_time(NOW):
        items = get_projects_health(db, user_id=user.id)
    assert items == []


def test_project_with_zero_entries_is_stale_with_nulls(db, frozen_time):
    user = make_user(db)
    make_project(db, user, name="empty")
    with frozen_time(NOW):
        items = get_projects_health(db, user_id=user.id)
    assert len(items) == 1
    p = items[0]
    assert p.project_name == "empty"
    assert p.days_since_last_activity is None
    assert p.status == ProjectHealthStatus.stale
    assert p.total_minutes_last_30d == 0
    assert p.percentage_of_total_last_30d == 0.0
    assert p.distinct_tasks_last_30d == 0
    assert p.consistency_last_7d == 0
    assert p.consistency_last_30d == 0


@pytest.mark.parametrize("days_ago,expected_status", [
    (0, ProjectHealthStatus.active),
    (7, ProjectHealthStatus.active),
    (8, ProjectHealthStatus.warming),
    (30, ProjectHealthStatus.warming),
    (31, ProjectHealthStatus.stale),
    (90, ProjectHealthStatus.stale),
])
def test_status_boundaries(db, frozen_time, days_ago, expected_status):
    user = make_user(db)
    project = make_project(db, user, name="p")
    start = NOW - timedelta(days=days_ago)
    make_entry(db, project, user, start=start, end=start + timedelta(minutes=30))
    with frozen_time(NOW):
        items = get_projects_health(db, user_id=user.id)
    assert items[0].status == expected_status
    assert items[0].days_since_last_activity == days_ago


def test_percentages_sum_to_one_when_activity_exists(db, frozen_time):
    user = make_user(db)
    p1 = make_project(db, user, name="p1")
    p2 = make_project(db, user, name="p2")
    anchor = NOW - timedelta(days=2)
    make_entry(db, p1, user, start=anchor, end=anchor + timedelta(minutes=60))
    make_entry(db, p2, user, start=anchor, end=anchor + timedelta(minutes=180))
    with frozen_time(NOW):
        items = get_projects_health(db, user_id=user.id)
    total_pct = sum(i.percentage_of_total_last_30d for i in items)
    assert total_pct == pytest.approx(1.0)
    by_name = {i.project_name: i for i in items}
    assert by_name["p1"].percentage_of_total_last_30d == pytest.approx(60 / 240)
    assert by_name["p2"].percentage_of_total_last_30d == pytest.approx(180 / 240)


def test_percentages_all_zero_when_no_30d_activity(db, frozen_time):
    user = make_user(db)
    p1 = make_project(db, user, name="old")
    old = NOW - timedelta(days=60)
    make_entry(db, p1, user, start=old, end=old + timedelta(minutes=60))
    with frozen_time(NOW):
        items = get_projects_health(db, user_id=user.id)
    assert items[0].percentage_of_total_last_30d == 0.0
    assert items[0].total_minutes_last_30d == 0
    assert items[0].days_since_last_activity == 60


def test_consistency_counts_distinct_local_days(db, frozen_time):
    user = make_user(db)
    project = make_project(db, user, name="p")
    for days_ago in (1, 2, 3, 6, 15, 29):
        base = NOW - timedelta(days=days_ago)
        make_entry(db, project, user, start=base, end=base + timedelta(minutes=30))
        make_entry(db, project, user, start=base + timedelta(hours=2),
                   end=base + timedelta(hours=2, minutes=30))
    with frozen_time(NOW):
        items = get_projects_health(db, user_id=user.id)
    p = items[0]
    assert p.consistency_last_7d == 4
    assert p.consistency_last_30d == 6


def test_distinct_tasks_last_30d(db, frozen_time):
    user = make_user(db)
    project = make_project(db, user, name="p")
    base = NOW - timedelta(days=3)
    make_entry(db, project, user, task="alpha", start=base, end=base + timedelta(minutes=30))
    make_entry(db, project, user, task="alpha", start=base + timedelta(hours=1),
               end=base + timedelta(hours=1, minutes=30))
    make_entry(db, project, user, task="beta", start=base + timedelta(hours=2),
               end=base + timedelta(hours=2, minutes=30))
    older = NOW - timedelta(days=60)
    make_entry(db, project, user, task="ancient", start=older,
               end=older + timedelta(minutes=30))
    with frozen_time(NOW):
        items = get_projects_health(db, user_id=user.id)
    assert items[0].distinct_tasks_last_30d == 2


def test_sort_by_days_since_asc_with_null_last(db, frozen_time):
    user = make_user(db)
    p_fresh = make_project(db, user, name="fresh")
    p_old = make_project(db, user, name="old")
    p_empty = make_project(db, user, name="empty")
    fresh_start = NOW - timedelta(days=1)
    make_entry(db, p_fresh, user, start=fresh_start,
               end=fresh_start + timedelta(minutes=30))
    old_start = NOW - timedelta(days=20)
    make_entry(db, p_old, user, start=old_start,
               end=old_start + timedelta(minutes=30))
    with frozen_time(NOW):
        items = get_projects_health(db, user_id=user.id)
    assert [i.project_name for i in items] == ["fresh", "old", "empty"]
    assert items[0].days_since_last_activity == 1
    assert items[1].days_since_last_activity == 20
    assert items[2].days_since_last_activity is None


def test_user_scope_excludes_other_users(db, frozen_time):
    me = make_user(db, username="me")
    other = make_user(db, username="other")
    make_project(db, me, name="mine")
    make_project(db, other, name="theirs")
    start = NOW - timedelta(days=1)
    for p_name, u in (("mine", me), ("theirs", other)):
        p = db.query(__import__("app.models", fromlist=["Project"]).Project).filter_by(
            name=p_name
        ).one()
        make_entry(db, p, u, start=start, end=start + timedelta(minutes=30))
    with frozen_time(NOW):
        items = get_projects_health(db, user_id=me.id)
    assert [i.project_name for i in items] == ["mine"]
