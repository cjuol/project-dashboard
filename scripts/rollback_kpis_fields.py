#!/usr/bin/env python3
"""Rollback: drop `category` and `estimated_minutes` from time_entries.

Uses the table-recreate pattern — portable across SQLite versions that lack
native DROP COLUMN. Keeps the original table as `time_entries_backup_<ts>`
so data is never lost on a single invocation. Prompts for confirmation unless
`--yes` is passed.

Idempotent: if neither column is present, exits 0 with a no-op message.
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


def _column_exists(conn, table: str, column: str) -> bool:
    rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
    return any(r[1] == column for r in rows)


def rollback(engine: Engine, *, backup_suffix: str | None = None) -> str | None:
    """Return the backup table name if rollback ran, None on no-op."""
    with engine.begin() as conn:
        has_category = _column_exists(conn, "time_entries", "category")
        has_estimate = _column_exists(conn, "time_entries", "estimated_minutes")
        if not (has_category or has_estimate):
            return None

        suffix = backup_suffix or datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        backup = f"time_entries_backup_{suffix}"

        conn.execute(text(f"ALTER TABLE time_entries RENAME TO {backup}"))
        conn.execute(text("""
            CREATE TABLE time_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                task VARCHAR(512) NOT NULL,
                note TEXT,
                start_time DATETIME NOT NULL,
                end_time DATETIME,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """))
        conn.execute(text(f"""
            INSERT INTO time_entries
                (id, user_id, project_id, task, note, start_time, end_time, created_at)
            SELECT id, user_id, project_id, task, note, start_time, end_time, created_at
            FROM {backup}
        """))
        conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_time_entries_user_id "
            "ON time_entries(user_id)"
        ))
        conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_time_entries_project_id "
            "ON time_entries(project_id)"
        ))
        conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_time_entries_start_time "
            "ON time_entries(start_time)"
        ))
        return backup


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--yes", action="store_true", help="skip confirmation prompt",
    )
    args = parser.parse_args()
    db_url = os.getenv("DATABASE_URL", "sqlite:////app/data/dashboard.db")
    if not args.yes:
        reply = input(
            f"About to rollback KPI fields on {db_url}. "
            "A backup table will be created. Continue? [y/N] "
        ).strip().lower()
        if reply != "y":
            print("aborted")
            return 1
    engine = create_engine(db_url)
    try:
        backup = rollback(engine)
    finally:
        engine.dispose()
    if backup is None:
        print("rollback_kpis_fields: columns already absent, nothing to do")
    else:
        print(f"rollback_kpis_fields: ok. Original rows kept in `{backup}`.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
