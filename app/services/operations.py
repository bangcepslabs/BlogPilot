from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.article import Article
from app.models.records import (
    AIRequestReservation,
    DailyAIUsage,
    FeedSource,
    GenerationJob,
    PublicationLog,
    ScheduledRun,
    SourceItem,
    TistoryPublisherHeartbeat,
    WorkerHeartbeat,
)
from app.services.discord_notifications import webhook_configured
from app.services.scheduler import KST, ensure_scheduler_config, next_collection_time
from app.services.worker_safety import local_usage_date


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
    if heartbeat and heartbeat.checked_at and heartbeat.available:
        checked_at = heartbeat.checked_at.replace(tzinfo=UTC) if heartbeat.checked_at.tzinfo is None else heartbeat.checked_at
        if (current - checked_at).total_seconds() <= 300:
            if heartbeat.ai_paused or heartbeat.queue_state == "AUTH_REQUIRED":
                worker_status = "auth_required"
            elif heartbeat.queue_state in {"PAUSED", "LIMIT_REACHED"}:
                worker_status = "paused"
            elif heartbeat.chatgpt_authenticated:
                worker_status = "online"
    worker_last_seen = _kst_iso(heartbeat.checked_at) if heartbeat else None
    publisher_heartbeat = db.get(TistoryPublisherHeartbeat, 1)
    publisher_status = "OFFLINE"
    publisher_last_seen = None
    if publisher_heartbeat is not None:
        publisher_last_seen = _kst_iso(publisher_heartbeat.checked_at)
        checked = publisher_heartbeat.checked_at
        checked = checked.replace(tzinfo=UTC) if checked.tzinfo is None else checked
        if (current - checked).total_seconds() <= 180:
            publisher_status = "PAUSED" if publisher_heartbeat.paused else publisher_heartbeat.state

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
    last_generation_success = db.scalar(
        select(func.max(AIRequestReservation.finished_at)).where(
            AIRequestReservation.status == "COMPLETED"
        )
    )
    last_generation_failure = db.scalar(
        select(func.max(AIRequestReservation.finished_at)).where(
            AIRequestReservation.status == "FAILED_NO_RETRY"
        )
    )
    counts = {
        "queued": db.scalar(
            select(func.count(GenerationJob.id)).where(GenerationJob.status == "AWAITING_HOST_CLI")
        )
        or 0,
        "running": db.scalar(
            select(func.count(GenerationJob.id)).where(GenerationJob.status == "HOST_CLI_RUNNING")
        )
        or 0,
        "succeeded": db.scalar(
            select(func.count(GenerationJob.id)).where(
                GenerationJob.status.in_(["SUCCEEDED", "REVIEW_PENDING"])
            )
        )
        or 0,
        "review_pending": db.scalar(
            select(func.count(GenerationJob.id)).where(GenerationJob.status == "REVIEW_PENDING")
        ) or 0,
        "failed": db.scalar(
            select(func.count(GenerationJob.id)).where(
                GenerationJob.status.in_(["FAILED_NO_RETRY", "REVIEW_REQUIRED"])
            )
        )
        or 0,
    }
    running_job = db.scalar(
        select(GenerationJob.status)
        .where(GenerationJob.status == "HOST_CLI_RUNNING")
        .order_by(GenerationJob.created_at)
        .limit(1)
    )
    from app.models.records import OperationalEvent
    from app.services.publishing.automatic import automatic_publication_available

    auto_publication_available = automatic_publication_available(config)
    latest_backup_success = db.scalar(select(OperationalEvent).where(
        OperationalEvent.kind == "BACKUP_SUCCEEDED"
    ).order_by(OperationalEvent.occurred_at.desc()).limit(1))
    latest_backup_failure = db.scalar(select(OperationalEvent).where(
        OperationalEvent.kind == "BACKUP_FAILED"
    ).order_by(OperationalEvent.occurred_at.desc()).limit(1))
    latest_success = max(
        (value for value in (last_success, last_generation_success) if value is not None),
        default=None,
    )
    latest_failure = max(
        (value for value in (last_failure, last_generation_failure) if value is not None),
        default=None,
    )
    return {
        "collection_enabled": config.collection_enabled,
        "collection_times": list(config.collection_times),
        "timezone": "Asia/Seoul",
        "scheduler_running": scheduler_running,
        "scheduler_state": "RUNNING" if scheduler_running else "STOPPED",
        "collection_schedule_state": (
            "SCHEDULED" if scheduler_running and config.collection_enabled
            else "CONFIGURED_SCHEDULER_STOPPED" if config.collection_enabled
            else "DISABLED"
        ),
        "last_collection_at": _kst_iso(latest_collection),
        "next_collection_at": _kst_iso(
            next_collection_time(
                list(config.collection_times),
                now=current,
                enabled=scheduler_running and config.collection_enabled,
            )
        ),
        "pending_jobs": counts["queued"],
        "current_generation_status": running_job or "idle",
        "last_success_at": _kst_iso(latest_success),
        "last_failure_at": _kst_iso(latest_failure),
        "last_generation_success_at": _kst_iso(last_generation_success),
        "last_generation_failure_at": _kst_iso(last_generation_failure),
        "generation_counts": counts,
        "today_generation_count": usage.reserved_count if usage else 0,
        "daily_generation_limit": min(2, config.daily_generation_limit),
        "daily_scheduled_generation_limit": min(1, config.daily_scheduled_generation_limit),
        "daily_publication_limit": min(3, config.daily_publication_limit),
        "automatic_publication_configured": config.automatic_publication_enabled,
        "automatic_publication_enabled": auto_publication_available,
        "publication_mode": config.publication_mode,
        "publication_times": list(config.publication_times),
        "publication_schedule_state": (
            "SCHEDULED" if scheduler_running and auto_publication_available
            else "CONFIGURED_SCHEDULER_STOPPED" if auto_publication_available
            else "HOST_GATE_DISABLED" if config.automatic_publication_enabled and config.publication_mode != "MANUAL"
            else "DISABLED"
        ),
        "next_publication_at": _kst_iso(next_collection_time(
            list(config.publication_times),
            now=current,
            enabled=scheduler_running and auto_publication_available,
        )),
        "minimum_recommendation_score": config.minimum_recommendation_score,
        "source_max_age_hours": config.source_max_age_hours,
        "ai_generation_schedule_enabled": config.ai_generation_enabled and config.ai_generation_support_confirmed,
        "automatic_approval_enabled": config.automatic_approval_enabled,
        "discord_notifications_enabled": config.discord_notifications_enabled,
        "discord_webhook_configured": webhook_configured(get_settings().discord_webhook_url),
        "automatic_publisher_queue_enabled": config.publisher_auto_queue_enabled,
        "automatic_publication": auto_publication_available,
        "generation_schedule_state": (
            "SCHEDULED" if (
                scheduler_running
                and config.ai_generation_enabled
                and config.ai_generation_support_confirmed
            )
            else "CONFIGURED_SCHEDULER_STOPPED" if (
                config.ai_generation_enabled and config.ai_generation_support_confirmed
            )
            else "DISABLED"
        ),
        "ai_generation_times": list(config.ai_generation_times),
        "next_generation_at": _kst_iso(next_collection_time(
            list(config.ai_generation_times),
            now=current,
            enabled=(
                scheduler_running
                and config.ai_generation_enabled
                and config.ai_generation_support_confirmed
            ),
        )),
        "worker_status": worker_status,
        "worker_queue_state": heartbeat.queue_state if heartbeat else "OFFLINE",
        "worker_last_seen_at": worker_last_seen,
        "queue_worker_enabled": config.queue_worker_enabled,
        "source_items": db.scalar(select(func.count(SourceItem.id))) or 0,
        "publisher_status": publisher_status,
        "publisher_last_seen_at": publisher_last_seen,
        "publisher_pending_jobs": db.scalar(
            select(func.count(Article.id)).where(
                Article.publication_status == "PUBLISHING", Article.deleted_at.is_(None)
            )
        ) or 0,
        "publisher_uncertain_jobs": db.scalar(
            select(func.count(Article.id)).where(
                Article.publication_status == "PUBLISH_UNCERTAIN", Article.deleted_at.is_(None)
            )
        ) or 0,
        "publisher_last_success_at": _kst_iso(db.scalar(
            select(func.max(PublicationLog.created_at)).where(PublicationLog.outcome == "PUBLISHED")
        )),
        "publisher_last_failure_at": _kst_iso(db.scalar(
            select(func.max(PublicationLog.created_at)).where(
                PublicationLog.outcome.in_(["PUBLISH_FAILED", "PUBLISH_UNCERTAIN"])
            )
        )),
        "automation_paused": config.automation_paused,
        "backup_last_success_at": _kst_iso(latest_backup_success.occurred_at) if latest_backup_success else None,
        "backup_last_failure_at": _kst_iso(latest_backup_failure.occurred_at) if latest_backup_failure else None,
    }
