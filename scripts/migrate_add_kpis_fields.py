#!/usr/bin/env python3
"""Add `category` and `estimated_minutes` to time_entries.

Atomic (single transaction), idempotent (PRAGMA column check), side-effect-free
when columns are already present.

Runs automatically via the lifespan hook in app/migrations.py. Can also be
invoked manually:

    DATABASE_URL=sqlite:////app/data/dashboard.db \\
    python scripts/migrate_add_kpis_fields.py

TODO(scale): the inference pass is O(n) per row (simple substring match). Fine
below ~10k entries; revisit with batched LIKE predicates if row count explodes.
"""
from __future__ import annotations

import os
import sys
from collections import Counter
from pathlib import Path

# Allow standalone invocation outside the app's PYTHONPATH.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.kpis.keywords import infer_category


def _column_exists(conn, table: str, column: str) -> bool:
    rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
    return any(r[1] == column for r in rows)


def migrate(engine: Engine) -> dict[str, int]:
    """Apply the migration. Returns a counter of category → count for the
    inference pass. Empty dict means "already migrated, nothing to do"."""
    summary: Counter[str] = Counter()
    with engine.begin() as conn:
        has_category = _column_exists(conn, "time_entries", "category")
        has_estimate = _column_exists(conn, "time_entries", "estimated_minutes")
        if has_category and has_estimate:
            return {}

        if not has_category:
            conn.execute(text(
                "ALTER TABLE time_entries "
                "ADD COLUMN category TEXT NOT NULL DEFAULT 'other'"
            ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_time_entries_category "
                "ON time_entries(category)"
            ))
        if not has_estimate:
            conn.execute(text(
                "ALTER TABLE time_entries "
                "ADD COLUMN estimated_minutes INTEGER"
            ))

        # Inference pass only for freshly-defaulted rows.
        rows = conn.execute(text(
            "SELECT id, task, note FROM time_entries WHERE category = 'other'"
        )).fetchall()
        for row in rows:
            entry_id = row[0]
            combined = f"{row[1] or ''} {row[2] or ''}".strip()
            inferred = infer_category(combined)
            summary[inferred] += 1
            if inferred != "other":
                conn.execute(
                    text(
                        "UPDATE time_entries SET category = :cat WHERE id = :id"
                    ),
                    {"cat": inferred, "id": entry_id},
                )
    return dict(summary)


def print_summary(summary: dict[str, int]) -> None:
    if not summary:
        print("migrate_add_kpis_fields: already migrated, nothing to do")
        return
    print("migrate_add_kpis_fields: inference summary")
    for cat, count in sorted(summary.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"  {cat:<10} {count}")


def main() -> int:
    db_url = os.getenv("DATABASE_URL", "sqlite:////app/data/dashboard.db")
    engine = create_engine(db_url)
    try:
        summary = migrate(engine)
    finally:
        engine.dispose()
    print_summary(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
