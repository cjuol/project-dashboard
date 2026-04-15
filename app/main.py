from contextlib import asynccontextmanager
from fastapi import FastAPI

from app.database import Base, engine
from app.routers import projects, time_entries
from app import views


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="Project Dashboard", version="0.1.0", lifespan=lifespan)

app.include_router(projects.router)
app.include_router(time_entries.router)
app.include_router(views.router)


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}
