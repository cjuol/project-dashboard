from __future__ import annotations

import os

os.environ.setdefault("SESSION_SECRET", "test-secret")
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from contextlib import contextmanager
from typing import Iterator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

try:
    import time_machine  # type: ignore[import-not-found]

    _TIME_LIB = "time_machine"
except ImportError:  # pragma: no cover
    import freezegun  # type: ignore[import-not-found]

    _TIME_LIB = "freezegun"


@pytest.fixture(scope="function")
def db() -> Iterator[Session]:
    from app.database import Base
    import app.models  # noqa: F401 — register mapped classes on Base.metadata

    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    TestSession = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, future=True
    )
    session = TestSession()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture(scope="function")
def auth_user(db: Session):
    from tests.factories import make_user

    return make_user(db)


@pytest.fixture(scope="function")
def client(db: Session, auth_user):
    from fastapi.testclient import TestClient

    from app.database import get_db as real_get_db
    from app.main import app

    def _override_get_db():
        yield db

    app.dependency_overrides[real_get_db] = _override_get_db
    c = TestClient(app)
    c.headers.update({"X-API-Token": auth_user.api_token})
    try:
        yield c
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def frozen_time():
    @contextmanager
    def _freeze(when):
        if _TIME_LIB == "time_machine":
            with time_machine.travel(when, tick=False) as traveller:
                yield traveller
        else:  # pragma: no cover
            with freezegun.freeze_time(when) as freezer:
                yield freezer

    return _freeze
