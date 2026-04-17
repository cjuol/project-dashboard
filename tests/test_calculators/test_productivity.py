from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.kpis.service import get_productivity
from tests.factories import make_entry, make_project, make_user

TZ = ZoneInfo("Europe/Madrid")


def _range(from_local: datetime, to_local: datetime) -> tuple[datetime, datetime]:
    return from_local, to_local


def test_empty_range_returns_zeros(db):
    user = make_user(db)
    result = get_productivity(
        db, user_id=user.id, project_id=None,
        from_ts=datetime(2026, 4, 1, tzinfo=TZ),
        to_ts=datetime(2026, 4, 10, tzinfo=TZ),
    )
    assert result.total_sessions == 0
    assert result.total_minutes == 0
    assert result.avg_session_minutes == 0.0
    assert result.abandoned_ratio == 0.0
    assert result.regular_ratio == 0.0
    assert result.focus_ratio == 0.0
    assert result.best_hour_of_day is None
    assert result.hour_distribution.morning == 0
    assert result.hour_distribution.afternoon == 0
    assert result.hour_distribution.evening == 0
    assert result.hour_distribution.night == 0


def test_three_buckets_sum_to_one(db):
    user = make_user(db)
    project = make_project(db, user)
    day = datetime(2026, 4, 15, 10, 0, tzinfo=TZ)
    make_entry(db, project, user, start=day, end=day + timedelta(minutes=5))    # abandoned
    make_entry(db, project, user, start=day, end=day + timedelta(minutes=20))   # regular
    make_entry(db, project, user, start=day, end=day + timedelta(minutes=60))   # focus

    result = get_productivity(
        db, user_id=user.id, project_id=None,
        from_ts=datetime(2026, 4, 15, tzinfo=TZ),
        to_ts=datetime(2026, 4, 16, tzinfo=TZ),
    )
    assert result.abandoned_sessions == 1
    assert result.regular_sessions == 1
    assert result.focus_sessions == 1
    assert result.total_sessions == 3
    assert result.total_minutes == 5 + 20 + 60
    assert result.abandoned_ratio + result.regular_ratio + result.focus_ratio == pytest.approx(1.0)
    assert result.abandoned_ratio == pytest.approx(1 / 3)
    assert result.regular_ratio == pytest.approx(1 / 3)
    assert result.focus_ratio == pytest.approx(1 / 3)


def test_bucket_boundaries_exact(db):
    """Exactly 10 min → regular, exactly 45 min → focus."""
    user = make_user(db)
    project = make_project(db, user)
    day = datetime(2026, 4, 15, 10, 0, tzinfo=TZ)
    make_entry(db, project, user, start=day, end=day + timedelta(minutes=9))   # abandoned
    make_entry(db, project, user, start=day, end=day + timedelta(minutes=10))  # regular
    make_entry(db, project, user, start=day, end=day + timedelta(minutes=44))  # regular
    make_entry(db, project, user, start=day, end=day + timedelta(minutes=45))  # focus

    result = get_productivity(
        db, user_id=user.id, project_id=None,
        from_ts=datetime(2026, 4, 15, tzinfo=TZ),
        to_ts=datetime(2026, 4, 16, tzinfo=TZ),
    )
    assert result.abandoned_sessions == 1
    assert result.regular_sessions == 2
    assert result.focus_sessions == 1


def test_session_crossing_midnight_splits_minutes(db):
    user = make_user(db)
    project = make_project(db, user)
    # 23:45 local to 00:15 local → 15 min hour 23 + 15 min hour 0
    # Both hours map to 'night' bucket → night total = 30
    start = datetime(2026, 4, 15, 23, 45, tzinfo=TZ)
    end = datetime(2026, 4, 16, 0, 15, tzinfo=TZ)
    make_entry(db, project, user, start=start, end=end)

    result = get_productivity(
        db, user_id=user.id, project_id=None,
        from_ts=datetime(2026, 4, 15, tzinfo=TZ),
        to_ts=datetime(2026, 4, 17, tzinfo=TZ),
    )
    assert result.total_minutes == 30
    assert result.hour_distribution.night == 30
    assert result.hour_distribution.morning == 0
    assert result.hour_distribution.afternoon == 0
    assert result.hour_distribution.evening == 0


def test_best_hour_reflects_range(db):
    user = make_user(db)
    project = make_project(db, user)
    start_9 = datetime(2026, 4, 10, 9, 0, tzinfo=TZ)
    make_entry(db, project, user, start=start_9, end=start_9 + timedelta(minutes=60))
    start_14 = datetime(2026, 4, 10, 14, 0, tzinfo=TZ)
    make_entry(db, project, user, start=start_14, end=start_14 + timedelta(minutes=30))

    result = get_productivity(
        db, user_id=user.id, project_id=None,
        from_ts=datetime(2026, 4, 10, tzinfo=TZ),
        to_ts=datetime(2026, 4, 11, tzinfo=TZ),
    )
    assert result.best_hour_of_day == 9
    # Morning bucket (6-11): hour 9 contributes 60.
    assert result.hour_distribution.morning == 60
    # Afternoon (12-17): hour 14 contributes 30.
    assert result.hour_distribution.afternoon == 30


def test_best_hour_narrows_to_subrange(db):
    """A smaller `to` must exclude entries outside it, shifting best_hour."""
    user = make_user(db)
    project = make_project(db, user)
    # Big hour-9 session on day 10.
    start_9 = datetime(2026, 4, 10, 9, 0, tzinfo=TZ)
    make_entry(db, project, user, start=start_9, end=start_9 + timedelta(minutes=180))
    # Hour-14 session on day 12 (outside narrowed range).
    start_14 = datetime(2026, 4, 12, 14, 0, tzinfo=TZ)
    make_entry(db, project, user, start=start_14, end=start_14 + timedelta(minutes=30))

    narrowed = get_productivity(
        db, user_id=user.id, project_id=None,
        from_ts=datetime(2026, 4, 10, tzinfo=TZ),
        to_ts=datetime(2026, 4, 11, tzinfo=TZ),
    )
    assert narrowed.best_hour_of_day == 9
    assert narrowed.total_sessions == 1


def test_dst_spring_forward_total_minutes_is_two_hours(db):
    """Session 01:30 → 04:30 local on 2026-03-29 spans 2 real hours despite
    wall-clock 'three hours', because 02:00-03:00 local doesn't exist.
    Total minutes must reflect real elapsed time, not wall-clock."""
    user = make_user(db)
    project = make_project(db, user)
    start = datetime(2026, 3, 29, 1, 30, tzinfo=TZ)  # CET +0100
    end = datetime(2026, 3, 29, 4, 30, tzinfo=TZ)    # CEST +0200
    make_entry(db, project, user, start=start, end=end)

    result = get_productivity(
        db, user_id=user.id, project_id=None,
        from_ts=datetime(2026, 3, 28, tzinfo=TZ),
        to_ts=datetime(2026, 3, 30, tzinfo=TZ),
    )
    assert result.total_minutes == 120  # 2 hours real time
    # Hour attribution in local wall-clock: 30 min @ hour 1, 60 min @ hour 3,
    # 30 min @ hour 4. Hour 2 MUST be absent (doesn't exist on this day).
    # All three hours map to 'night' bucket (1 and 3 and 4 all in [0,6)).
    assert result.hour_distribution.night == 120


def test_project_scope_excludes_other_projects(db):
    user = make_user(db)
    p1 = make_project(db, user, name="p1")
    p2 = make_project(db, user, name="p2")
    start = datetime(2026, 4, 10, 10, 0, tzinfo=TZ)
    make_entry(db, p1, user, start=start, end=start + timedelta(minutes=60))
    make_entry(db, p2, user, start=start, end=start + timedelta(minutes=120))

    result = get_productivity(
        db, user_id=user.id, project_id=p1.id,
        from_ts=datetime(2026, 4, 10, tzinfo=TZ),
        to_ts=datetime(2026, 4, 11, tzinfo=TZ),
    )
    assert result.total_minutes == 60
    assert result.total_sessions == 1


def test_user_scope_excludes_other_users(db):
    me = make_user(db, username="me")
    other = make_user(db, username="other")
    p_me = make_project(db, me, name="mine")
    p_other = make_project(db, other, name="theirs")
    start = datetime(2026, 4, 10, 10, 0, tzinfo=TZ)
    make_entry(db, p_me, me, start=start, end=start + timedelta(minutes=30))
    make_entry(db, p_other, other, start=start, end=start + timedelta(minutes=90))

    result = get_productivity(
        db, user_id=me.id, project_id=None,
        from_ts=datetime(2026, 4, 10, tzinfo=TZ),
        to_ts=datetime(2026, 4, 11, tzinfo=TZ),
    )
    assert result.total_sessions == 1
    assert result.total_minutes == 30


def test_active_sessions_are_excluded(db):
    """end_time IS NULL entries cannot contribute to productivity — they
    have no duration yet."""
    user = make_user(db)
    project = make_project(db, user)
    from app.models import TimeEntry

    # Make an active entry directly (factory always sets end).
    active = TimeEntry(
        user_id=user.id,
        project_id=project.id,
        task="active",
        start_time=datetime(2026, 4, 10, 10, 0),
        end_time=None,
    )
    db.add(active)
    db.commit()

    result = get_productivity(
        db, user_id=user.id, project_id=None,
        from_ts=datetime(2026, 4, 10, tzinfo=TZ),
        to_ts=datetime(2026, 4, 11, tzinfo=TZ),
    )
    assert result.total_sessions == 0
