from __future__ import annotations

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import StaticPool


def test_project_name_unique_per_user(db):
    from tests.factories import make_project, make_user

    u1 = make_user(db)
    u2 = make_user(db)

    # Two different users may each own a project with the same name.
    p1 = make_project(db, u1, name="shared")
    p2 = make_project(db, u2, name="shared")
    assert p1.id != p2.id
    assert p1.name == p2.name == "shared"

    # The same user may not own two projects with the same name.
    with pytest.raises(IntegrityError):
        make_project(db, u1, name="shared")
    db.rollback()


def test_project_name_migration_drops_global_unique():
    from scripts.migrate_project_name_unique import migrate

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE projects ("
                "id INTEGER PRIMARY KEY, "
                "user_id INTEGER NOT NULL, "
                "name VARCHAR(255) NOT NULL)"
            )
        )
        # Old schema: global UNIQUE on name.
        conn.execute(text("CREATE UNIQUE INDEX ix_projects_name ON projects (name)"))
        conn.execute(
            text("INSERT INTO projects (id, user_id, name) VALUES (1, 1, 'blog')")
        )

    assert migrate(engine) is True  # applied

    with engine.connect() as conn:
        idx = {
            r[1]: r[2]
            for r in conn.execute(text("PRAGMA index_list(projects)")).fetchall()
        }

    assert idx["ix_projects_name"] == 0  # name index is now non-unique
    assert idx["uq_projects_user_name"] == 1  # composite (user_id, name) is unique

    # Two users can now share a name; the same user cannot.
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO projects (id, user_id, name) VALUES (2, 2, 'blog')"))
        with pytest.raises(IntegrityError):
            conn.execute(
                text("INSERT INTO projects (id, user_id, name) VALUES (3, 1, 'blog')")
            )

    assert migrate(engine) is False  # idempotent
