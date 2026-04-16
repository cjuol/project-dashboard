import os
import secrets
from pathlib import Path

import bcrypt
from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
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
        user = db.get(User, int(uid))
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


@router.get("/profile", response_class=HTMLResponse)
def profile_page(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    from app.views import _sidebar_projects
    return templates.TemplateResponse(
        request,
        "profile.html",
        {
            "user": user,
            "message": None,
            "error": None,
            "active": None,
            "sidebar_projects": _sidebar_projects(db, user),
        },
    )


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
    ctx = {"user": user, "message": None, "error": None, "active": None}
    if is_demo_user(user):
        ctx["error"] = "Acción deshabilitada en modo demo"
        from app.views import _sidebar_projects
        ctx["sidebar_projects"] = _sidebar_projects(db, user)
        return templates.TemplateResponse(request, "profile.html", ctx, status_code=403)
    if not verify_password(current_password, user.password_hash):
        ctx["error"] = "Contraseña actual incorrecta"
    elif len(new_password_) < 8:
        ctx["error"] = "La nueva contraseña debe tener al menos 8 caracteres"
    elif new_password_ != confirm_password:
        ctx["error"] = "Las contraseñas no coinciden"
    else:
        user.password_hash = hash_password(new_password_)
        db.commit()
        ctx["message"] = "Contraseña actualizada"
    from app.views import _sidebar_projects
    ctx["sidebar_projects"] = _sidebar_projects(db, user)
    return templates.TemplateResponse(request, "profile.html", ctx)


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
