from __future__ import annotations

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from scripts.migrate_add_kpis_fields import migrate
from scripts.rollback_kpis_fields import rollback


def _fresh_engine():
    return create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )


def _create_pre_kpis_schema(engine):
    """Build a time_entries table at the pre-migration state."""
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE time_entries ("
            "  id INTEGER PRIMARY KEY AUTOINCREMENT,"
            "  user_id INTEGER NOT NULL,"
            "  project_id INTEGER NOT NULL,"
            "  task VARCHAR(512) NOT NULL,"
            "  note TEXT,"
            "  start_time DATETIME NOT NULL,"
            "  end_time DATETIME,"
            "  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"
            ")"
        ))


def _insert_rows(engine, rows):
    with engine.begin() as conn:
        for task, note in rows:
            conn.execute(
                text(
                    "INSERT INTO time_entries "
                    "(user_id, project_id, task, note, start_time) "
                    "VALUES (1, 1, :task, :note, '2026-01-01 10:00:00')"
                ),
                {"task": task, "note": note},
            )


def _columns(engine, table):
    with engine.begin() as conn:
        return [r[1] for r in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()]


def test_migrate_adds_columns_first_run():
    engine = _fresh_engine()
    _create_pre_kpis_schema(engine)
    summary = migrate(engine)
    assert summary == {}  # no rows to infer
    cols = _columns(engine, "time_entries")
    assert "category" in cols
    assert "estimated_minutes" in cols


def test_migrate_idempotent_second_run():
    engine = _fresh_engine()
    _create_pre_kpis_schema(engine)
    migrate(engine)
    summary = migrate(engine)
    assert summary == {}  # already-migrated sentinel


def test_migrate_default_other_when_no_keyword_matches():
    engine = _fresh_engine()
    _create_pre_kpis_schema(engine)
    _insert_rows(engine, [("random unmatched text", None)])
    summary = migrate(engine)
    assert summary == {"other": 1}
    with engine.begin() as conn:
        row = conn.execute(
            text("SELECT category, estimated_minutes FROM time_entries")
        ).fetchone()
    assert row[0] == "other"
    assert row[1] is None


@pytest.mark.parametrize("task,expected", [
    ("new api endpoint", "backend"),
    ("sql query optimization", "backend"),
    ("update user model", "backend"),
    ("css layout work", "frontend"),
    ("new react component", "frontend"),
    ("fix pytest flaky test", "testing"),
    ("bug in login", "debug"),
    ("got an error in prod", "debug"),
    ("update readme file", "docs"),
    ("docker compose tweak", "devops"),
    ("setup ci pipeline", "devops"),
    ("refactor helper module", "refactor"),
    ("team sync meeting", "meetings"),
    ("a standup call", "meetings"),
    ("undescribed chore", "other"),
])
def test_migrate_infers_category_from_task(task, expected):
    engine = _fresh_engine()
    _create_pre_kpis_schema(engine)
    _insert_rows(engine, [(task, None)])
    migrate(engine)
    with engine.begin() as conn:
        cat = conn.execute(
            text("SELECT category FROM time_entries")
        ).scalar_one()
    assert cat == expected, f"{task!r} → {cat!r}, expected {expected!r}"


def test_migrate_keyword_order_frontend_beats_debug():
    """'fix css layout' matches both frontend (css) and debug (fix); frontend
    must win because its row appears first in KEYWORD_RULES."""
    engine = _fresh_engine()
    _create_pre_kpis_schema(engine)
    _insert_rows(engine, [("fix css layout", None)])
    migrate(engine)
    with engine.begin() as conn:
        cat = conn.execute(
            text("SELECT category FROM time_entries")
        ).scalar_one()
    assert cat == "frontend"


def test_migrate_does_not_reclassify_on_second_run():
    """Second run must not re-infer rows already classified."""
    engine = _fresh_engine()
    _create_pre_kpis_schema(engine)
    _insert_rows(engine, [("fix bug in api", None)])  # inferred backend first
    migrate(engine)
    with engine.begin() as conn:
        # Manually reclassify to simulate user correction
        conn.execute(text("UPDATE time_entries SET category = 'debug' WHERE id = 1"))
    migrate(engine)
    with engine.begin() as conn:
        cat = conn.execute(
            text("SELECT category FROM time_entries")
        ).scalar_one()
    assert cat == "debug"  # user correction NOT overwritten


def test_rollback_removes_columns_and_keeps_backup():
    engine = _fresh_engine()
    _create_pre_kpis_schema(engine)
    _insert_rows(engine, [("original row", None)])
    migrate(engine)
    backup = rollback(engine, backup_suffix="T")
    assert backup == "time_entries_backup_T"
    cols = _columns(engine, "time_entries")
    assert "category" not in cols
    assert "estimated_minutes" not in cols
    backup_cols = _columns(engine, backup)
    assert "category" in backup_cols
    with engine.begin() as conn:
        row = conn.execute(text("SELECT task FROM time_entries")).scalar_one()
    assert row == "original row"


def test_rollback_idempotent_when_columns_absent():
    engine = _fresh_engine()
    _create_pre_kpis_schema(engine)
    result = rollback(engine)
    assert result is None
