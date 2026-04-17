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
    minutes_per_hour: list[int]  # length 24; index = 0-23 local hour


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


class TopTaskItem(BaseModel):
    task: str
    total_minutes: int
    project_name: str


class EstimationAccuracy(BaseModel):
    entries_with_estimation: int
    avg_deviation_percent: float | None
    by_category: dict[str, float]


class EstimationResponse(BaseModel):
    avg_minutes_by_category: dict[str, float]
    top_5_expensive_tasks: list[TopTaskItem]
    estimation_accuracy: EstimationAccuracy


class HeatmapCell(BaseModel):
    day_of_week: int  # 0=Monday, 6=Sunday (ISO)
    hour: int
    minutes: int


class PatternsResponse(BaseModel):
    heatmap: list[HeatmapCell]
    days_worked_last_30d: int
    days_not_worked_last_30d: int
    median_gap_between_sessions_hours: dict[str, float]
    longest_streak_days: int
    current_streak_days: int
