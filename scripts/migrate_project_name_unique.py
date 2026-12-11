#!/usr/bin/env python3
"""Make project names unique per-user instead of globally.

The old schema enforced a global UNIQUE on ``projects.name`` via the
``ix_projects_name`` unique index, so two users could not each own a project
with the same name. This migration:

1. drops the global unique index ``ix_projects_name``,
2. re-creates it as a plain (non-unique) index for name lookups,
3. creates ``uq_projects_user_name`` — a UNIQUE index on (user_id, name).

Idempotent: it checks for ``uq_projects_user_name`` before acting and is a no-op
once present. Safe: the old global uniqueness guarantees no existing row can
violate the new composite constraint, so no table rebuild is required.

Runs automatically via the lifespan hook in app/migrations.py. Can also be
invoked manually:

    DATABASE_URL=sqlite:////app/data/dashboard.db \\
    python scripts/migrate_project_name_unique.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Allow standalone invocation outside the app's PYTHONPATH.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


def _index_exists(conn, name: str) -> bool:
    rows = conn.execute(text("PRAGMA index_list(projects)")).fetchall()
    return any(r[1] == name for r in rows)


def migrate(engine: Engine) -> bool:
    """Apply the migration. Returns True if it changed anything."""
    with engine.begin() as conn:
        if _index_exists(conn, "uq_projects_user_name"):
            return False
        conn.execute(text("DROP INDEX IF EXISTS ix_projects_name"))
        conn.execute(
            text("CREATE INDEX IF NOT EXISTS ix_projects_name ON projects (name)")
        )
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_projects_user_name "
                "ON projects (user_id, name)"
            )
        )
    return True


def main() -> int:
    db_url = os.getenv("DATABASE_URL", "sqlite:////app/data/dashboard.db")
    engine = create_engine(db_url)
    try:
        changed = migrate(engine)
    finally:
        engine.dispose()
    print("migrate_project_name_unique:", "applied" if changed else "already migrated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
