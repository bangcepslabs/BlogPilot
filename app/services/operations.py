from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.records import (
    DailyAIUsage,
    FeedSource,
    GenerationJob,
    ScheduledRun,
    SourceItem,
    WorkerHeartbeat,
)
from app.services.scheduler import KST, ensure_scheduler_config, next_collection_time
from app.services.worker_safety import local_usage_date, worker_is_ready


def _kst_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(KST).isoformat()


def operations_snapshot(db: Session, *, scheduler_running: bool, now: datetime | None = None) -> dict:
    current = now or datetime.now(UTC)
    config = ensure_scheduler_config(db)
    heartbeat = db.get(WorkerHeartbeat, 1)
    worker_status = "offline"
    if heartbeat and heartbeat.ai_paused:
        worker_status = "paused"
    elif worker_is_ready(db, now=current):
        worker_status = "online"

    usage = db.get(DailyAIUsage, local_usage_date(current))
    latest_collection = db.scalar(select(func.max(FeedSource.last_checked_at)))
    last_success = db.scalar(
        select(ScheduledRun.finished_at)
        .where(ScheduledRun.task_kind == "collection", ScheduledRun.status == "SUCCEEDED")
        .order_by(ScheduledRun.finished_at.desc())
        .limit(1)
    )
    last_failure = db.scalar(
        select(ScheduledRun.finished_at)
        .where(ScheduledRun.task_kind == "collection", ScheduledRun.status.in_(["FAILED", "PARTIAL"]))
        .order_by(ScheduledRun.finished_at.desc())
        .limit(1)
    )
    running_job = db.scalar(
        select(GenerationJob.status)
        .where(GenerationJob.status == "HOST_CLI_RUNNING")
        .order_by(GenerationJob.created_at)
        .limit(1)
    )
    return {
        "collection_enabled": config.collection_enabled,
        "collection_times": list(config.collection_times),
        "timezone": "Asia/Seoul",
        "scheduler_running": scheduler_running,
        "last_collection_at": _kst_iso(latest_collection),
        "next_collection_at": _kst_iso(
            next_collection_time(
                list(config.collection_times), now=current, enabled=config.collection_enabled
            )
        ),
        "pending_jobs": db.scalar(
            select(func.count(GenerationJob.id)).where(GenerationJob.status == "AWAITING_HOST_CLI")
        )
        or 0,
        "current_generation_status": running_job or "idle",
        "last_success_at": _kst_iso(last_success),
        "last_failure_at": _kst_iso(last_failure),
        "today_generation_count": usage.reserved_count if usage else 0,
        "daily_generation_limit": 2,
        "worker_status": worker_status,
        "ai_generation_schedule_enabled": False,
        "source_items": db.scalar(select(func.count(SourceItem.id))) or 0,
    }
