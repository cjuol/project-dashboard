"""Estimation calculator: avg per category, top-5 heaviest tasks, accuracy."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.kpis.queries import fetch_completed_entries_rich
from app.kpis.schemas import EstimationAccuracy, EstimationResponse, TopTaskItem

BY_CATEGORY_MIN_SAMPLES = 3


def estimation(
    db: Session,
    *,
    user_id: int,
    project_id: int | None,
    from_utc_naive: datetime,
    to_utc_naive: datetime,
    tz: ZoneInfo,  # noqa: ARG001 — kept for signature parity; estimation has no TZ logic
) -> EstimationResponse:
    rows = fetch_completed_entries_rich(
        db,
        user_id=user_id,
        project_id=project_id,
        from_utc_naive=from_utc_naive,
        to_utc_naive=to_utc_naive,
    )

    # avg_minutes_by_category
    minutes_by_cat: dict[str, list[int]] = defaultdict(list)
    for _, _, _, category, duration, _ in rows:
        if duration <= 0:
            continue
        minutes_by_cat[category].append(duration)
    avg_minutes_by_category = {
        cat: round(sum(durations) / len(durations), 1)
        for cat, durations in minutes_by_cat.items()
    }

    # top_5_expensive_tasks: group by (project_name, task)
    totals: dict[tuple[str, str], int] = defaultdict(int)
    for _, project_name, task, _, duration, _ in rows:
        if duration <= 0:
            continue
        totals[(project_name, task)] += duration
    top_5 = [
        TopTaskItem(task=task, total_minutes=total, project_name=project_name)
        for (project_name, task), total in sorted(
            totals.items(), key=lambda kv: (-kv[1], kv[0][0], kv[0][1])
        )[:5]
    ]

    # estimation_accuracy: only entries with a positive estimation.
    deviations: list[float] = []
    deviations_by_cat: dict[str, list[float]] = defaultdict(list)
    for _, _, _, category, duration, estimated in rows:
        if estimated is None or estimated <= 0:
            continue
        dev = (duration - estimated) / estimated * 100
        deviations.append(dev)
        deviations_by_cat[category].append(dev)

    entries_with_estimation = len(deviations)
    avg_deviation_percent: float | None
    if entries_with_estimation > 0:
        avg_deviation_percent = round(sum(deviations) / entries_with_estimation, 1)
    else:
        avg_deviation_percent = None

    by_category = {
        cat: round(sum(devs) / len(devs), 1)
        for cat, devs in deviations_by_cat.items()
        if len(devs) >= BY_CATEGORY_MIN_SAMPLES
    }

    return EstimationResponse(
        avg_minutes_by_category=avg_minutes_by_category,
        top_5_expensive_tasks=top_5,
        estimation_accuracy=EstimationAccuracy(
            entries_with_estimation=entries_with_estimation,
            avg_deviation_percent=avg_deviation_percent,
            by_category=by_category,
        ),
    )
