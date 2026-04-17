"""KPI endpoints. Every endpoint scoped to the authenticated user."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth import require_user_api
from app.database import get_db
from app.kpis.schemas import ProductivityResponse
from app.kpis.service import get_productivity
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
