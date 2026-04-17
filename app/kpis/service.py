"""Service layer for KPI endpoints: param normalization, TZ resolution, dispatch."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.kpis.calculators.estimation import estimation as estimation_calc
from app.kpis.calculators.patterns import patterns as patterns_calc
from app.kpis.calculators.productivity import productivity as productivity_calc
from app.kpis.calculators.projects_health import projects_health as projects_health_calc
from app.kpis.schemas import (
    EstimationResponse,
    PatternsResponse,
    ProductivityResponse,
    ProjectHealthItem,
)


def _resolve_tz() -> ZoneInfo:
    return ZoneInfo(os.getenv("DASHBOARD_TZ", "Europe/Madrid"))


def _to_naive_utc(dt: datetime) -> datetime:
    """Coerce an input datetime (aware or naive) to naive UTC for DB comparison.

    Naive inputs are assumed to be UTC already (matches the existing storage
    convention in this codebase — start_time/end_time columns hold naive UTC)."""
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _normalize_range(
    from_ts: datetime | None,
    to_ts: datetime | None,
    *,
    default_span_days: int = 30,
) -> tuple[datetime, datetime]:
    now_utc_naive = datetime.now(timezone.utc).replace(tzinfo=None)
    to_naive = _to_naive_utc(to_ts) if to_ts is not None else now_utc_naive
    from_naive = (
        _to_naive_utc(from_ts) if from_ts is not None
        else to_naive - timedelta(days=default_span_days)
    )
    return from_naive, to_naive


def get_productivity(
    db: Session,
    *,
    user_id: int,
    project_id: int | None,
    from_ts: datetime | None,
    to_ts: datetime | None,
) -> ProductivityResponse:
    from_naive, to_naive = _normalize_range(from_ts, to_ts)
    return productivity_calc(
        db,
        user_id=user_id,
        project_id=project_id,
        from_utc_naive=from_naive,
        to_utc_naive=to_naive,
        tz=_resolve_tz(),
    )


def get_projects_health(db: Session, *, user_id: int) -> list[ProjectHealthItem]:
    return projects_health_calc(db, user_id=user_id, tz=_resolve_tz())


def get_estimation(
    db: Session,
    *,
    user_id: int,
    project_id: int | None,
    from_ts: datetime | None,
    to_ts: datetime | None,
) -> EstimationResponse:
    from_naive, to_naive = _normalize_range(from_ts, to_ts)
    return estimation_calc(
        db,
        user_id=user_id,
        project_id=project_id,
        from_utc_naive=from_naive,
        to_utc_naive=to_naive,
        tz=_resolve_tz(),
    )


def get_patterns(
    db: Session,
    *,
    user_id: int,
    project_id: int | None,
    from_ts: datetime | None,
    to_ts: datetime | None,
) -> PatternsResponse:
    from_naive, to_naive = _normalize_range(from_ts, to_ts)
    return patterns_calc(
        db,
        user_id=user_id,
        project_id=project_id,
        from_utc_naive=from_naive,
        to_utc_naive=to_naive,
        tz=_resolve_tz(),
    )
