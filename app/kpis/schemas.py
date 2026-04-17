"""Pydantic response models for KPI endpoints."""
from __future__ import annotations

import enum

from pydantic import BaseModel


class HourDistribution(BaseModel):
    morning: int
    afternoon: int
    evening: int
    night: int


class ProductivityResponse(BaseModel):
    total_minutes: int
    total_sessions: int
    avg_session_minutes: float

    abandoned_ratio: float
    regular_ratio: float
    focus_ratio: float

    abandoned_sessions: int
    regular_sessions: int
    focus_sessions: int

    best_hour_of_day: int | None
    hour_distribution: HourDistribution


class ProjectHealthStatus(str, enum.Enum):
    active = "active"
    warming = "warming"
    stale = "stale"


class ProjectHealthItem(BaseModel):
    project_id: int
    project_name: str
    days_since_last_activity: int | None
    total_minutes_last_30d: int
    percentage_of_total_last_30d: float
    distinct_tasks_last_30d: int
    consistency_last_7d: int
    consistency_last_30d: int
    status: ProjectHealthStatus
