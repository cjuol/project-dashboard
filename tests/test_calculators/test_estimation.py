from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.kpis.service import get_estimation
from tests.factories import make_entry, make_project, make_user

TZ = ZoneInfo("Europe/Madrid")
FROM = datetime(2026, 4, 1, tzinfo=TZ)
TO = datetime(2026, 4, 20, tzinfo=TZ)
ANCHOR = datetime(2026, 4, 10, 10, 0, tzinfo=TZ)


def _mk(db, project, user, *, duration, category="other", estimate=None):
    make_entry(
        db, project, user,
        start=ANCHOR,
        end=ANCHOR + timedelta(minutes=duration),
        category=category,
        estimated_minutes=estimate,
    )


def test_empty_range_returns_zeros(db):
    user = make_user(db)
    result = get_estimation(
        db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
    )
    assert result.avg_minutes_by_category == {}
    assert result.top_5_expensive_tasks == []
    assert result.estimation_accuracy.entries_with_estimation == 0
    assert result.estimation_accuracy.avg_deviation_percent is None
    assert result.estimation_accuracy.by_category == {}


def test_avg_minutes_by_category_only_includes_categories_with_entries(db):
    user = make_user(db)
    project = make_project(db, user)
    _mk(db, project, user, duration=60, category="backend")
    _mk(db, project, user, duration=40, category="backend")
    _mk(db, project, user, duration=30, category="frontend")

    result = get_estimation(
        db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
    )
    assert result.avg_minutes_by_category == {"backend": 50.0, "frontend": 30.0}
    assert "debug" not in result.avg_minutes_by_category


def test_top_5_tasks_ordering_and_grouping(db):
    user = make_user(db)
    p1 = make_project(db, user, name="alpha")
    p2 = make_project(db, user, name="beta")
    # "oauth" in p1 appears twice → merged (60 + 120 = 180)
    _mk(db, p1, user, duration=60)  # task=work default
    make_entry(
        db, p1, user, task="oauth", start=ANCHOR, end=ANCHOR + timedelta(minutes=60),
    )
    make_entry(
        db, p1, user, task="oauth",
        start=ANCHOR + timedelta(hours=2),
        end=ANCHOR + timedelta(hours=2, minutes=120),
    )
    # "stockfish" in p2 with 200 min
    make_entry(
        db, p2, user, task="stockfish",
        start=ANCHOR, end=ANCHOR + timedelta(minutes=200),
    )
    # One-off short task
    make_entry(
        db, p1, user, task="tiny", start=ANCHOR, end=ANCHOR + timedelta(minutes=5),
    )

    result = get_estimation(
        db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
    )
    tasks = result.top_5_expensive_tasks
    assert len(tasks) == 4
    assert tasks[0].task == "stockfish"
    assert tasks[0].total_minutes == 200
    assert tasks[1].task == "oauth"
    assert tasks[1].total_minutes == 180  # merged
    assert tasks[1].project_name == "alpha"


def test_top_5_caps_at_five(db):
    user = make_user(db)
    project = make_project(db, user)
    for i in range(10):
        make_entry(
            db, project, user, task=f"t{i}",
            start=ANCHOR, end=ANCHOR + timedelta(minutes=10 + i),
        )
    result = get_estimation(
        db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
    )
    assert len(result.top_5_expensive_tasks) == 5


def test_accuracy_formula_positive_and_negative(db):
    """Positive deviation = went over estimate; negative = overestimated."""
    user = make_user(db)
    project = make_project(db, user)
    # actual 90, estimated 60 → (90-60)/60*100 = +50
    _mk(db, project, user, duration=90, estimate=60)
    # actual 30, estimated 60 → -50
    _mk(db, project, user, duration=30, estimate=60)
    # average = 0
    result = get_estimation(
        db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
    )
    assert result.estimation_accuracy.entries_with_estimation == 2
    assert result.estimation_accuracy.avg_deviation_percent == pytest.approx(0.0)


def test_by_category_threshold_absent_below_three(db):
    user = make_user(db)
    project = make_project(db, user)
    _mk(db, project, user, duration=60, category="backend", estimate=60)
    _mk(db, project, user, duration=90, category="backend", estimate=60)
    result = get_estimation(
        db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
    )
    assert "backend" not in result.estimation_accuracy.by_category
    assert result.estimation_accuracy.entries_with_estimation == 2


def test_by_category_threshold_present_at_three(db):
    user = make_user(db)
    project = make_project(db, user)
    # Three backend with estimations — threshold hits.
    _mk(db, project, user, duration=60, category="backend", estimate=60)   # 0%
    _mk(db, project, user, duration=90, category="backend", estimate=60)   # +50%
    _mk(db, project, user, duration=120, category="backend", estimate=60)  # +100%
    # Two debug — should NOT show up.
    _mk(db, project, user, duration=50, category="debug", estimate=40)     # +25
    _mk(db, project, user, duration=40, category="debug", estimate=40)     # 0

    result = get_estimation(
        db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
    )
    assert "backend" in result.estimation_accuracy.by_category
    assert result.estimation_accuracy.by_category["backend"] == pytest.approx(50.0)
    assert "debug" not in result.estimation_accuracy.by_category


def test_entries_with_zero_estimate_are_excluded_from_accuracy(db):
    user = make_user(db)
    project = make_project(db, user)
    _mk(db, project, user, duration=60, estimate=0)  # skipped
    _mk(db, project, user, duration=60, estimate=30)  # kept, +100%
    result = get_estimation(
        db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
    )
    assert result.estimation_accuracy.entries_with_estimation == 1
    assert result.estimation_accuracy.avg_deviation_percent == pytest.approx(100.0)


def test_entries_without_estimation_are_ignored_by_accuracy(db):
    user = make_user(db)
    project = make_project(db, user)
    _mk(db, project, user, duration=60)  # no estimate
    _mk(db, project, user, duration=60, estimate=60)
    result = get_estimation(
        db, user_id=user.id, project_id=None, from_ts=FROM, to_ts=TO,
    )
    assert result.estimation_accuracy.entries_with_estimation == 1
    assert result.estimation_accuracy.avg_deviation_percent == pytest.approx(0.0)


def test_project_and_user_scope(db):
    me = make_user(db, username="me")
    other = make_user(db, username="other")
    p_me1 = make_project(db, me, name="mine1")
    p_me2 = make_project(db, me, name="mine2")
    p_other = make_project(db, other, name="theirs")
    _mk(db, p_me1, me, duration=60)
    _mk(db, p_me2, me, duration=120)
    _mk(db, p_other, other, duration=999)

    result_scoped = get_estimation(
        db, user_id=me.id, project_id=p_me1.id, from_ts=FROM, to_ts=TO,
    )
    assert len(result_scoped.top_5_expensive_tasks) == 1
    assert result_scoped.top_5_expensive_tasks[0].project_name == "mine1"

    result_all_mine = get_estimation(
        db, user_id=me.id, project_id=None, from_ts=FROM, to_ts=TO,
    )
    names = {t.project_name for t in result_all_mine.top_5_expensive_tasks}
    assert names == {"mine1", "mine2"}  # other excluded
