import csv
import io
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path

import bcrypt
from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile, File, status
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Project, TimeEntry, User
from app.demo import is_demo_user

TEMPLATES_DIR = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

router = APIRouter(tags=["auth"])


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode(), hashed.encode())
    except Exception:
        return False


def new_api_token() -> str:
    return secrets.token_urlsafe(32)


def new_password() -> str:
    return secrets.token_urlsafe(12)


def get_session_secret() -> str:
    env = os.getenv("SESSION_SECRET")
    if env:
        return env
    db_url = os.getenv("DATABASE_URL", "sqlite:////app/data/dashboard.db")
    if db_url.startswith("sqlite:///"):
        db_path = Path(db_url.replace("sqlite:///", "", 1))
        secret_path = db_path.parent / "session_secret"
    else:
        secret_path = Path("/tmp/dashboard_session_secret")
    if secret_path.exists():
        return secret_path.read_text().strip()
    secret = secrets.token_urlsafe(48)
    secret_path.parent.mkdir(parents=True, exist_ok=True)
    secret_path.write_text(secret)
    try:
        os.chmod(secret_path, 0o600)
    except OSError:
        pass
    return secret


def get_current_user(request: Request, db: Session) -> User | None:
    uid = request.session.get("user_id") if hasattr(request, "session") else None
    if uid:
        try:
            user = db.get(User, int(uid))
        except (TypeError, ValueError):
            user = None
        if user is not None:
            return user
    token = request.headers.get("X-API-Token")
    if token:
        return db.scalars(select(User).where(User.api_token == token)).first()
    return None


def require_user_api(
    request: Request, db: Session = Depends(get_db)
) -> User:
    user = get_current_user(request, db)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return user


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    if user is not None:
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(
        request, "login.html", {"error": None, "username": ""}
    )


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.scalars(select(User).where(User.username == username)).first()
    if user is None or not verify_password(password, user.password_hash):
        return templates.TemplateResponse(
            request,
            "login.html",
            {"error": "Usuario o contraseña incorrectos", "username": username},
            status_code=401,
        )
    request.session["user_id"] = user.id
    return RedirectResponse("/", status_code=303)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


def _profile_ctx(
    db: Session,
    user: User,
    *,
    message: str | None = None,
    error: str | None = None,
    import_summary: dict | None = None,
) -> dict:
    from app.views import _sidebar_projects
    return {
        "user": user,
        "message": message,
        "error": error,
        "active": None,
        "sidebar_projects": _sidebar_projects(db, user),
        "import_summary": import_summary,
    }


@router.get("/profile", response_class=HTMLResponse)
def profile_page(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(request, "profile.html", _profile_ctx(db, user))


@router.post("/profile/password")
def change_password(
    request: Request,
    current_password: str = Form(...),
    new_password_: str = Form(..., alias="new_password"),
    confirm_password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = get_current_user(request, db)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    if is_demo_user(user):
        return templates.TemplateResponse(
            request,
            "profile.html",
            _profile_ctx(db, user, error="Acción deshabilitada en modo demo"),
            status_code=403,
        )
    error = None
    message = None
    if not verify_password(current_password, user.password_hash):
        error = "Contraseña actual incorrecta"
    elif len(new_password_) < 8:
        error = "La nueva contraseña debe tener al menos 8 caracteres"
    elif new_password_ != confirm_password:
        error = "Las contraseñas no coinciden"
    else:
        user.password_hash = hash_password(new_password_)
        db.commit()
        message = "Contraseña actualizada"
    return templates.TemplateResponse(
        request, "profile.html", _profile_ctx(db, user, message=message, error=error)
    )


@router.post("/profile/token/rotate")
def rotate_token(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    if is_demo_user(user):
        raise HTTPException(status_code=403, detail="Acción deshabilitada en modo demo")
    user.api_token = new_api_token()
    db.commit()
    return RedirectResponse("/profile", status_code=303)


CSV_HEADER = ["project", "task", "start", "end", "note"]

MAX_IMPORT_ROWS = 5000


def _parse_csv_datetime(value: str) -> datetime:
    v = (value or "").strip()
    if not v:
        raise ValueError("empty datetime")
    if v.endswith("Z"):
        v = v[:-1] + "+00:00"
    dt = datetime.fromisoformat(v)
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


@router.get("/profile/entries/export")
def export_entries_csv(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    if user is None:
        return RedirectResponse("/login", status_code=303)

    rows = (
        db.query(TimeEntry, Project.name)
        .join(Project, Project.id == TimeEntry.project_id)
        .filter(TimeEntry.user_id == user.id)
        .order_by(TimeEntry.start_time.asc())
        .all()
    )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_HEADER)
    for entry, project_name in rows:
        writer.writerow([
            project_name,
            entry.task,
            entry.start_time.replace(tzinfo=timezone.utc).isoformat(),
            entry.end_time.replace(tzinfo=timezone.utc).isoformat() if entry.end_time else "",
            entry.note or "",
        ])
    buf.seek(0)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    filename = f"time-entries-{user.username}-{stamp}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/profile/entries/import")
async def import_entries_csv(
    request: Request,
    file: UploadFile | None = File(None),
    text: str | None = Form(None),
    db: Session = Depends(get_db),
):
    user = get_current_user(request, db)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    if is_demo_user(user):
        return templates.TemplateResponse(
            request,
            "profile.html",
            _profile_ctx(db, user, error="Acción deshabilitada en modo demo"),
            status_code=403,
        )

    raw: str | None = None
    if file is not None and file.filename:
        try:
            raw = (await file.read()).decode("utf-8-sig")
        except UnicodeDecodeError:
            return templates.TemplateResponse(
                request,
                "profile.html",
                _profile_ctx(db, user, error="El archivo debe estar en UTF-8"),
                status_code=400,
            )
    elif text and text.strip():
        raw = text.lstrip("\ufeff")

    if raw is None:
        return templates.TemplateResponse(
            request,
            "profile.html",
            _profile_ctx(db, user, error="Sube un archivo CSV o pega contenido"),
            status_code=400,
        )

    reader = csv.DictReader(io.StringIO(raw))
    missing = [h for h in ("project", "task", "start") if h not in (reader.fieldnames or [])]
    if missing:
        return templates.TemplateResponse(
            request,
            "profile.html",
            _profile_ctx(
                db,
                user,
                error=f"Cabeceras obligatorias ausentes: {', '.join(missing)}",
            ),
            status_code=400,
        )

    project_cache: dict[str, Project | None] = {}
    # Preload existing (project_id, start_time) keys once so dedup is a single
    # query instead of one per row (N+1).
    existing_keys: set[tuple[int, datetime]] = {
        (pid, st)
        for pid, st in db.query(TimeEntry.project_id, TimeEntry.start_time)
        .filter(TimeEntry.user_id == user.id)
        .all()
    }
    inserted = 0
    skipped_dup = 0
    errors: list[str] = []
    truncated = False

    for idx, row in enumerate(reader, start=2):
        if idx > MAX_IMPORT_ROWS + 1:
            truncated = True
            break

        project_name = (row.get("project") or "").strip()
        task = (row.get("task") or "").strip()
        start_raw = (row.get("start") or "").strip()
        end_raw = (row.get("end") or "").strip()
        note = (row.get("note") or "").strip() or None

        if not project_name or not task or not start_raw:
            errors.append(f"fila {idx}: faltan campos obligatorios")
            continue

        if project_name not in project_cache:
            q = db.query(Project).filter(Project.name == project_name)
            if not user.is_admin:
                q = q.filter(Project.user_id == user.id)
            project_cache[project_name] = q.first()
        project = project_cache[project_name]
        if project is None:
            errors.append(f"fila {idx}: proyecto '{project_name}' no encontrado")
            continue

        try:
            start_dt = _parse_csv_datetime(start_raw)
            end_dt = _parse_csv_datetime(end_raw) if end_raw else None
        except ValueError:
            errors.append(f"fila {idx}: fecha inválida")
            continue
        if end_dt is not None and end_dt < start_dt:
            errors.append(f"fila {idx}: end < start")
            continue

        key = (project.id, start_dt)
        if key in existing_keys:
            skipped_dup += 1
            continue

        db.add(
            TimeEntry(
                user_id=user.id,
                project_id=project.id,
                task=task,
                note=note,
                start_time=start_dt,
                end_time=end_dt,
            )
        )
        existing_keys.add(key)
        inserted += 1

    if truncated:
        errors.append(f"Import limitado a {MAX_IMPORT_ROWS} filas; el resto fue ignorado.")
    if inserted:
        db.commit()

    summary = {
        "inserted": inserted,
        "skipped_dup": skipped_dup,
        "errors": errors[:20],
        "error_count": len(errors),
    }
    message = f"Importadas {inserted} · duplicadas {skipped_dup} · errores {len(errors)}"
    if truncated:
        message += f" (limitado a {MAX_IMPORT_ROWS} filas)"
    return templates.TemplateResponse(
        request,
        "profile.html",
        _profile_ctx(db, user, message=message, import_summary=summary),
    )


@router.post("/api/auth/login")
def api_login(
    payload: dict,
    db: Session = Depends(get_db),
):
    username = (payload or {}).get("username")
    password = (payload or {}).get("password")
    if not username or not password:
        raise HTTPException(400, "username and password required")
    user = db.scalars(select(User).where(User.username == username)).first()
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(401, "invalid credentials")
    return {
        "user_id": user.id,
        "username": user.username,
        "api_token": user.api_token,
        "is_admin": user.is_admin,
    }


@router.get("/api/auth/me")
def api_me(user: User = Depends(require_user_api)):
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "is_admin": user.is_admin,
    }
