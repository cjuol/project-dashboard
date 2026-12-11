import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware

from app.auth import get_session_secret
from app.database import Base, SessionLocal, engine
from app.demo import is_demo_mode
from app.migrations import run_migrations
from app.readme_sync import sync_from_readme
from app.routers import projects, time_entries, users
from app.kpis.router import router as kpis_router
from app import auth, views


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        run_migrations(engine, db)
        sync_from_readme(db)
        if is_demo_mode():
            from scripts.seed_demo import ensure_demo
            ensure_demo(db)
    finally:
        db.close()
    yield


app = FastAPI(title="Project Dashboard", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    SessionMiddleware,
    secret_key=get_session_secret(),
    session_cookie="dashboard_session",
    max_age=60 * 60 * 24 * 30,
    same_site="lax",
    https_only=os.getenv("SESSION_HTTPS_ONLY", "0") == "1",
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(projects.router)
app.include_router(time_entries.router)
app.include_router(kpis_router)
app.include_router(views.router)


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}
