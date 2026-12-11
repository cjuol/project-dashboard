from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from app.time_utils import day_bounds, minutes_by_local_date, overlap_minutes

# Europe/Madrid is the default DASHBOARD_TZ in tests; in December it is UTC+1.


def test_overlap_minutes_active_entry_counts_only_elapsed_in_window():
    now = datetime(2026, 12, 11, 12, 0, 0)
    today_start, _, _ = day_bounds(now)
    # Active session started 3 days ago; only the portion inside today counts.
    start = now - timedelta(days=3)
    assert overlap_minutes(start, None, today_start, now) == 13 * 60


def test_overlap_minutes_cross_midnight_entry():
    now = datetime(2026, 12, 11, 12, 0, 0)
    today_start, _, _ = day_bounds(now)
    start = datetime(2026, 12, 10, 23, 0, 0)
    end = datetime(2026, 12, 11, 1, 0, 0)
    assert overlap_minutes(start, end, today_start, now) == 120


def test_overlap_minutes_before_window_is_zero():
    now = datetime(2026, 12, 11, 12, 0, 0)
    today_start, _, _ = day_bounds(now)
    start = now - timedelta(days=10)
    end = now - timedelta(days=9)
    assert overlap_minutes(start, end, today_start, now) == 0


def test_minutes_by_local_date_splits_cross_midnight():
    # 23:00 UTC = 00:00 Madrid next day; 01:00 UTC = 02:00 Madrid.
    start = datetime(2026, 12, 10, 23, 0, 0)
    end = datetime(2026, 12, 11, 1, 0, 0)
    assert minutes_by_local_date(start, end) == {date(2026, 12, 11): 120}


def test_minutes_by_local_date_splits_across_two_local_days():
    # 22:00 UTC = 23:00 Madrid (10 Dec); 00:30 UTC = 01:30 Madrid (11 Dec).
    start = datetime(2026, 12, 10, 22, 0, 0)
    end = datetime(2026, 12, 11, 0, 30, 0)
    assert minutes_by_local_date(start, end) == {
        date(2026, 12, 10): 60,
        date(2026, 12, 11): 90,
    }


def test_overview_splits_cross_midnight_entry(client, db, auth_user, frozen_time):
    from tests.factories import make_entry, make_project

    project = make_project(db, auth_user)
    target = datetime(2026, 12, 11, 12, 0, 0, tzinfo=timezone.utc)

    with frozen_time(target):
        make_entry(
            db,
            project,
            auth_user,
            start=datetime(2026, 12, 10, 22, 0, 0, tzinfo=timezone.utc),
            end=datetime(2026, 12, 11, 0, 30, 0, tzinfo=timezone.utc),
            task="cross-midnight",
        )
        resp = client.get("/api/stats/overview")
        assert resp.status_code == 200
        body = resp.json()

    # 150 total minutes split as 60 (10 Dec) + 90 (11 Dec).
    assert body["today_minutes"] == 90
    assert body["week_minutes"] == 150
    assert body["month_minutes"] == 150
