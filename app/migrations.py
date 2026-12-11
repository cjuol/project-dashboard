import os
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.auth import hash_password, new_api_token, new_password
from app.models import User


OWNER_USERNAME = "cristobal"
OWNER_EMAIL = "c.jurado.oller@gmail.com"


def _column_exists(conn, table: str, column: str) -> bool:
    rows = conn.execute(text(f"PRAGMA table_info({table})")).fetchall()
    return any(r[1] == column for r in rows)


def _add_user_id_column(engine: Engine, table: str, owner_id: int) -> None:
    with engine.begin() as conn:
        if _column_exists(conn, table, "user_id"):
            return
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN user_id INTEGER REFERENCES users(id)"))
        conn.execute(text(f"UPDATE {table} SET user_id = :uid WHERE user_id IS NULL"),
                     {"uid": owner_id})


def _backfill_user_ids(engine: Engine, owner_id: int) -> None:
    with engine.begin() as conn:
        conn.execute(text("UPDATE projects SET user_id = :uid WHERE user_id IS NULL"),
                     {"uid": owner_id})
        conn.execute(text("UPDATE time_entries SET user_id = :uid WHERE user_id IS NULL"),
                     {"uid": owner_id})


def _ensure_owner(db: Session, data_dir: Path) -> User:
    owner = db.query(User).filter(User.username == OWNER_USERNAME).one_or_none()
    if owner is not None:
        return owner

    pwd = new_password()
    token = new_api_token()
    owner = User(
        username=OWNER_USERNAME,
        email=OWNER_EMAIL,
        password_hash=hash_password(pwd),
        api_token=token,
        is_admin=True,
    )
    db.add(owner)
    db.commit()
    db.refresh(owner)

    creds_path = data_dir / "INITIAL_CREDENTIALS.txt"
    creds_path.write_text(
        f"username: {OWNER_USERNAME}\n"
        f"email: {OWNER_EMAIL}\n"
        f"password: {pwd}\n"
        f"api_token: {token}\n"
        f"is_admin: true\n"
        "\n"
        "Change the password at /profile (web) or via CLI.\n"
    )
    try:
        os.chmod(creds_path, 0o600)
    except OSError:
        pass

    print("=" * 60, flush=True)
    print("INITIAL ADMIN USER CREATED", flush=True)
    print(f"  username: {OWNER_USERNAME}", flush=True)
    print(f"  password: {pwd}", flush=True)
    print(f"  api_token: {token}", flush=True)
    print(f"  credentials also saved to: {creds_path}", flush=True)
    print("=" * 60, flush=True)

    return owner


def _data_dir_from_db_url() -> Path:
    db_url = os.getenv("DATABASE_URL", "sqlite:////app/data/dashboard.db")
    if db_url.startswith("sqlite:///"):
        return Path(db_url.replace("sqlite:///", "", 1)).parent
    return Path("/app/data")


def run_migrations(engine: Engine, db: Session) -> None:
    data_dir = _data_dir_from_db_url()
    data_dir.mkdir(parents=True, exist_ok=True)

    owner = _ensure_owner(db, data_dir)
    _add_user_id_column(engine, "projects", owner.id)
    _add_user_id_column(engine, "time_entries", owner.id)
    _backfill_user_ids(engine, owner.id)

    # KPIs Phase 6: add category + estimated_minutes. Idempotent on re-boot.
    from scripts.migrate_add_kpis_fields import (
        migrate as migrate_kpis_fields,
        print_summary,
    )

    summary = migrate_kpis_fields(engine)
    if summary:
        print_summary(summary)

    # Project names are unique per-user, not globally.
    from scripts.migrate_project_name_unique import migrate as migrate_name_unique

    if migrate_name_unique(engine):
        print("migrate_project_name_unique: applied")
