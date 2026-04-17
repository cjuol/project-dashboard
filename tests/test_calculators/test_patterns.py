from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.kpis.service import get_patterns
from tests.factories import make_entry, make_project, make_user

TZ = ZoneInfo("Europe/Madrid")
NOW = datetime(2026, 4, 17, 10, 0, 0, tzinfo=timezone.utc)  # Friday
FROM = datetime(2026, 4, 1, tzinfo=TZ)
TO = datetime(2026, 4, 30, tzinfo=TZ)


def test_empty_state(db, frozen_time):
    user = make_user(db)
    with frozen_time(NOW):
        result = get_patterns(
            db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
        )
    assert result.heatmap == []
    assert result.days_worked_last_30d == 0
    assert result.days_not_worked_last_30d == 30
    assert result.median_gap_between_sessions_hours == {}
    assert result.longest_streak_days == 0
    assert result.current_streak_days == 0


def test_heatmap_cells_only_include_minutes_above_zero(db, frozen_time):
    user = make_user(db)
    project = make_project(db, user)
    # Wednesday 2026-04-15 10:00 local, 60 min.
    start = datetime(2026, 4, 15, 10, 0, tzinfo=TZ)
    make_entry(db, project, user, start=start, end=start + timedelta(minutes=60))
    with frozen_time(NOW):
        result = get_patterns(
            db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
        )
    # Single cell: weekday=2 (Wednesday), hour=10, minutes=60.
    assert len(result.heatmap) == 1
    cell = result.heatmap[0]
    assert cell.day_of_week == 2
    assert cell.hour == 10
    assert cell.minutes == 60


def test_heatmap_session_crossing_hours_splits_cells(db, frozen_time):
    user = make_user(db)
    project = make_project(db, user)
    # Thursday 2026-04-16 09:45 local, 30 min → 15 min hour 9 + 15 min hour 10.
    start = datetime(2026, 4, 16, 9, 45, tzinfo=TZ)
    make_entry(db, project, user, start=start, end=start + timedelta(minutes=30))
    with frozen_time(NOW):
        result = get_patterns(
            db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
        )
    cells = {(c.day_of_week, c.hour): c.minutes for c in result.heatmap}
    assert cells == {(3, 9): 15, (3, 10): 15}


def test_days_worked_last_30d(db, frozen_time):
    user = make_user(db)
    project = make_project(db, user)
    # 5 sessions on 5 distinct days within last 30d.
    for offset in (1, 2, 5, 10, 20):
        day = NOW - timedelta(days=offset)
        make_entry(db, project, user, start=day, end=day + timedelta(minutes=30))
    # Session outside 30d window (shouldn't count).
    oldest = NOW - timedelta(days=60)
    make_entry(db, project, user, start=oldest, end=oldest + timedelta(minutes=30))
    with frozen_time(NOW):
        result = get_patterns(
            db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
        )
    assert result.days_worked_last_30d == 5
    assert result.days_not_worked_last_30d == 25


def test_median_gap_caps_outliers_at_168h(db, frozen_time):
    """Second gap is 300h (>168), must be capped to 168 before entering
    the median calculation."""
    user = make_user(db)
    project = make_project(db, user, name="alpha")
    s1 = datetime(2026, 4, 1, 10, 0, tzinfo=TZ)
    e1 = s1 + timedelta(minutes=60)
    s2 = e1 + timedelta(hours=2)
    e2 = s2 + timedelta(minutes=60)
    s3 = e2 + timedelta(hours=300)  # will be capped to 168
    e3 = s3 + timedelta(minutes=60)
    for s, e in ((s1, e1), (s2, e2), (s3, e3)):
        make_entry(db, project, user, start=s, end=e)
    with frozen_time(NOW):
        result = get_patterns(
            db,
            user_id=user.id,
            project_id=None,
            from_ts=datetime(2026, 3, 1, tzinfo=TZ),
            to_ts=datetime(2026, 5, 1, tzinfo=TZ),
        )
    assert "alpha" in result.median_gap_between_sessions_hours
    # Gaps after cap: [2.0, 168.0]. Median = 85.0.
    assert result.median_gap_between_sessions_hours["alpha"] == pytest.approx(85.0)


def test_median_gap_is_median_not_mean(db, frozen_time):
    """Four sessions → three gaps [2, 2, 100]. Median = 2, mean = 34.67.
    The response value must be 2.0 — proves median is used, not mean."""
    user = make_user(db)
    project = make_project(db, user, name="alpha")
    s = datetime(2026, 4, 1, 10, 0, tzinfo=TZ)
    # 4 sessions: gaps of 2h, 2h, 100h between them.
    sessions = []
    cursor = s
    for gap_h in (None, 2, 2, 100):
        if gap_h is not None:
            cursor = sessions[-1][1] + timedelta(hours=gap_h)
        end = cursor + timedelta(minutes=30)
        sessions.append((cursor, end))
    for start, end in sessions:
        make_entry(db, project, user, start=start, end=end)
    with frozen_time(NOW):
        result = get_patterns(
            db,
            user_id=user.id,
            project_id=None,
            from_ts=datetime(2026, 3, 1, tzinfo=TZ),
            to_ts=datetime(2026, 5, 1, tzinfo=TZ),
        )
    assert result.median_gap_between_sessions_hours["alpha"] == pytest.approx(2.0)


def test_median_gap_absent_when_less_than_two_sessions(db, frozen_time):
    user = make_user(db)
    project = make_project(db, user, name="lonely")
    s = datetime(2026, 4, 10, 10, 0, tzinfo=TZ)
    make_entry(db, project, user, start=s, end=s + timedelta(minutes=30))
    with frozen_time(NOW):
        result = get_patterns(
            db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
        )
    assert "lonely" not in result.median_gap_between_sessions_hours


def test_longest_streak_historical(db, frozen_time):
    user = make_user(db)
    project = make_project(db, user)
    # Streak of 4 days: 2026-04-10 to 2026-04-13.
    for d in range(10, 14):
        start = datetime(2026, 4, d, 10, 0, tzinfo=TZ)
        make_entry(db, project, user, start=start, end=start + timedelta(minutes=30))
    # Streak of 2 days ending yesterday-ish: 2026-04-15, 16.
    for d in (15, 16):
        start = datetime(2026, 4, d, 10, 0, tzinfo=TZ)
        make_entry(db, project, user, start=start, end=start + timedelta(minutes=30))
    with frozen_time(NOW):
        result = get_patterns(
            db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
        )
    assert result.longest_streak_days == 4


def test_current_streak_counts_back_from_today_or_yesterday(db, frozen_time):
    user = make_user(db)
    project = make_project(db, user)
    # NOW = 2026-04-17 (Friday, Madrid local).
    # Activity today, yesterday, day-before-yesterday = streak 3.
    for d in (15, 16, 17):
        start = datetime(2026, 4, d, 10, 0, tzinfo=TZ)
        make_entry(db, project, user, start=start, end=start + timedelta(minutes=30))
    with frozen_time(NOW):
        result = get_patterns(
            db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
        )
    assert result.current_streak_days == 3


def test_current_streak_is_zero_when_gap_at_today_and_yesterday(db, frozen_time):
    user = make_user(db)
    project = make_project(db, user)
    # Activity 3 days ago but NOT today or yesterday → current streak = 0.
    start = datetime(2026, 4, 14, 10, 0, tzinfo=TZ)
    make_entry(db, project, user, start=start, end=start + timedelta(minutes=30))
    with frozen_time(NOW):
        result = get_patterns(
            db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
        )
    assert result.current_streak_days == 0


def test_current_streak_anchors_on_yesterday_when_today_missing(db, frozen_time):
    user = make_user(db)
    project = make_project(db, user)
    # NO activity today; yesterday (2026-04-16) and previous 2 days → streak 3.
    for d in (14, 15, 16):
        start = datetime(2026, 4, d, 10, 0, tzinfo=TZ)
        make_entry(db, project, user, start=start, end=start + timedelta(minutes=30))
    with frozen_time(NOW):
        result = get_patterns(
            db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
        )
    assert result.current_streak_days == 3


def test_streak_crosses_dst_spring_forward(db, frozen_time):
    """Activity on consecutive local calendar dates across DST transition
    must count as a continuous streak — date arithmetic is tz-agnostic."""
    user = make_user(db)
    project = make_project(db, user)
    # DST spring-forward 2026-03-29 in Madrid.
    # Sessions on 03-28, 03-29, 03-30 → streak of 3.
    for d in (28, 29, 30):
        start = datetime(2026, 3, d, 10, 0, tzinfo=TZ)
        make_entry(db, project, user, start=start, end=start + timedelta(minutes=30))
    with frozen_time(datetime(2026, 3, 31, 10, 0, tzinfo=timezone.utc)):
        result = get_patterns(
            db,
            user_id=user.id,
            project_id=None,
            from_ts=datetime(2026, 3, 1, tzinfo=TZ),
            to_ts=datetime(2026, 4, 1, tzinfo=TZ),
        )
    # Longest streak must see all three days as consecutive.
    assert result.longest_streak_days == 3


def test_user_scope_for_streaks(db, frozen_time):
    me = make_user(db, username="me")
    other = make_user(db, username="other")
    me_proj = make_project(db, me, name="mine")
    other_proj = make_project(db, other, name="theirs")
    for d in (10, 11, 12):
        start = datetime(2026, 4, d, 10, 0, tzinfo=TZ)
        make_entry(db, me_proj, me, start=start, end=start + timedelta(minutes=30))
    # Other user has longer streak, must not leak.
    for d in range(1, 10):
        start = datetime(2026, 4, d, 10, 0, tzinfo=TZ)
        make_entry(db, other_proj, other, start=start, end=start + timedelta(minutes=30))
    with frozen_time(NOW):
        result = get_patterns(
            db, user_id=me.id, project_id=None, from_ts=FROM, to_ts=TO,
        )
    assert result.longest_streak_days == 3
