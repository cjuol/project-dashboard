"""KPI endpoints. Every endpoint scoped to the authenticated user."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth import require_user_api
from app.database import get_db
from app.kpis.schemas import (
    EstimationResponse,
    PatternsResponse,
    ProductivityResponse,
    ProjectHealthItem,
)
from app.kpis.service import (
    get_estimation,
    get_patterns,
    get_productivity,
    get_projects_health,
)
from app.models import User

router = APIRouter(prefix="/api/kpis", tags=["kpis"])


@router.get("/productivity", response_model=ProductivityResponse)
def productivity_endpoint(
    project_id: int | None = Query(default=None),
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(require_user_api),
) -> ProductivityResponse:
    return get_productivity(
        db,
        user_id=user.id,
        project_id=project_id,
        from_ts=from_,
        to_ts=to,
    )


@router.get("/projects-health", response_model=list[ProjectHealthItem])
def projects_health_endpoint(
    db: Session = Depends(get_db),
    user: User = Depends(require_user_api),
) -> list[ProjectHealthItem]:
    return get_projects_health(db, user_id=user.id)


@router.get("/estimation", response_model=EstimationResponse)
def estimation_endpoint(
    project_id: int | None = Query(default=None),
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(require_user_api),
) -> EstimationResponse:
    return get_estimation(
        db,
        user_id=user.id,
        project_id=project_id,
        from_ts=from_,
        to_ts=to,
    )


@router.get("/patterns", response_model=PatternsResponse)
def patterns_endpoint(
    project_id: int | None = Query(default=None),
    from_: datetime | None = Query(default=None, alias="from"),
    to: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(require_user_api),
) -> PatternsResponse:
    return get_patterns(
        db,
        user_id=user.id,
        project_id=project_id,
        from_ts=from_,
        to_ts=to,
    )
