"""Pydantic response models for KPI endpoints."""
from __future__ import annotations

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
