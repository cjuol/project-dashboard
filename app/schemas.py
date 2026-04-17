from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field

from app.models import ProjectStatus, TimeEntryCategory


class ProjectBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    stack: str | None = Field(default=None, max_length=255)
    repo_url: str | None = Field(default=None, max_length=512)
    status: ProjectStatus = ProjectStatus.active


class ProjectCreate(ProjectBase):
    pass


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    stack: str | None = Field(default=None, max_length=255)
    repo_url: str | None = Field(default=None, max_length=512)
    status: ProjectStatus | None = None


class ProjectRead(ProjectBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime


class TimeEntryCreate(BaseModel):
    task: str = Field(..., min_length=1, max_length=512)
    note: str | None = None
    start_time: datetime
    end_time: datetime | None = None
    category: TimeEntryCategory = TimeEntryCategory.other
    estimated_minutes: int | None = Field(default=None, ge=0)


class TimeEntryUpdate(BaseModel):
    task: str | None = Field(default=None, min_length=1, max_length=512)
    note: str | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None
    category: TimeEntryCategory | None = None
    estimated_minutes: int | None = Field(default=None, ge=0)


class TimeEntryStart(BaseModel):
    task: str = Field(..., min_length=1, max_length=512)
    note: str | None = None
    category: TimeEntryCategory = TimeEntryCategory.other
    estimated_minutes: int | None = Field(default=None, ge=0)


class TimeEntryStop(BaseModel):
    note: str | None = None


class TimeEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    task: str
    note: str | None
    start_time: datetime
    end_time: datetime | None
    duration: int | None
    created_at: datetime
    category: TimeEntryCategory
    estimated_minutes: int | None


class TaskBreakdown(BaseModel):
    task: str
    minutes: int
    entries: int


class DailyBreakdown(BaseModel):
    day: str
    minutes: int


class ProjectStats(BaseModel):
    project_id: int
    total_minutes: int
    week_minutes: int
    entries_count: int
    top_tasks: list[TaskBreakdown]
    by_day: list[DailyBreakdown]


class ProjectOverview(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    status: ProjectStatus
    total_minutes: int
    last_activity: datetime | None


class OverviewStats(BaseModel):
    today_minutes: int
    week_minutes: int
    month_minutes: int
    active_projects: int
    total_projects: int
    projects: list[ProjectOverview]
