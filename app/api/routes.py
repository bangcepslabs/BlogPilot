import hmac
import json
import os
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.models.article import Article, ArticleStatus
from app.models.records import GenerationJob, OperationalEvent, ScheduledRun, SourceItem
from app.schemas.system import SystemStatus
from app.services.operations import operations_snapshot
from app.services.research.feeds import FEEDS, seed_feeds
from app.services.research.recommendations import recommendation_data
from app.version import APP_VERSION

router = APIRouter()
SERVICE_STARTED_AT = datetime.now(UTC)


@router.get("/api/v1/monitoring/homepilot")
def homepilot_status(
    request: Request,
    db: Session = Depends(get_db),  # noqa: B008
    x_homepilot_token: str = Header(default="", alias="X-HomePilot-Token"),
):
    """Read-only, redacted status contract for a separately configured HomePilot client."""
    configured = get_settings().homepilot_status_token
    if len(configured) < 32:
        raise HTTPException(status_code=503, detail="HomePilot 읽기 전용 토큰이 설정되지 않았다.")
    if not hmac.compare_digest(configured, x_homepilot_token):
        raise HTTPException(status_code=401, detail="인증이 필요하다.")
    db.execute(text("SELECT 1"))
    scheduler = getattr(request.app.state, "collection_scheduler", None)
    operations = operations_snapshot(db, scheduler_running=bool(scheduler and scheduler.running))
    events = list(db.scalars(
        select(OperationalEvent)
        .where(OperationalEvent.status == "OPEN")
        .order_by(OperationalEvent.occurred_at.desc())
        .limit(20)
    ))
    latest_release_check = db.scalar(
        select(OperationalEvent)
        .where(OperationalEvent.kind == "GITHUB_RELEASE_CHECKED")
        .order_by(OperationalEvent.occurred_at.desc())
        .limit(1)
    )
    release_summary = None
    if latest_release_check:
        try:
            stored = json.loads(latest_release_check.details)
            release_summary = {
                "tag": stored.get("tag"),
                "sha": stored.get("sha"),
                "checks": stored.get("checks"),
                "update_available": stored.get("update_available", False),
                "checked_at": latest_release_check.occurred_at.isoformat(),
            }
        except (TypeError, ValueError, AttributeError):
            release_summary = {"status": "UNKNOWN"}
    latest_collection = db.scalar(
        select(ScheduledRun)
        .where(ScheduledRun.task_kind == "collection")
        .order_by(ScheduledRun.started_at.desc())
        .limit(1)
    )
    latest_generation = db.scalar(
        select(GenerationJob).order_by(GenerationJob.created_at.desc()).limit(1)
    )
    collection_summary = {}
    if latest_collection:
        try:
            raw_summary = json.loads(latest_collection.result_summary or "{}")
            collection_summary = raw_summary if isinstance(raw_summary, dict) else {}
        except (TypeError, ValueError):
            collection_summary = {}
    now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
    next_backup = now_kst.replace(hour=4, minute=30, second=0, microsecond=0)
    if next_backup <= now_kst:
        next_backup += timedelta(days=1)
    return {
        "service": "BlogPilot",
        "version": APP_VERSION,
        "health": "ok",
        "database": "ok",
        "scheduler": {
            "state": operations["scheduler_state"],
            "collection_enabled": operations["collection_enabled"],
            "collection_times": operations["collection_times"],
            "next_collection_at": operations["next_collection_at"],
            "generation_enabled": operations["ai_generation_schedule_enabled"],
            "next_generation_at": operations["next_generation_at"],
        },
        "worker": {
            "status": operations["worker_status"],
            "queue_state": operations["worker_queue_state"],
            "last_seen_at": operations["worker_last_seen_at"],
            "pending_count": operations["generation_counts"]["queued"],
            "running_count": operations["generation_counts"]["running"],
            "last_success_at": operations["last_generation_success_at"],
            "last_failure_at": operations["last_generation_failure_at"],
        },
        "publisher": {
            "status": operations["publisher_status"],
            "last_seen_at": operations["publisher_last_seen_at"],
            "pending_count": operations["publisher_pending_jobs"],
            "uncertain_count": operations["publisher_uncertain_jobs"],
            "last_success_at": operations["publisher_last_success_at"],
            "last_failure_at": operations["publisher_last_failure_at"],
        },
        "automation_paused": operations["automation_paused"],
        "counts": {
            "sources": operations["source_items"],
            "review_pending": db.scalar(select(func.count(Article.id)).where(Article.status == ArticleStatus.REVIEW_PENDING)) or 0,
            "approved": db.scalar(select(func.count(Article.id)).where(Article.status == ArticleStatus.APPROVED)) or 0,
            "publisher_pending": operations["publisher_pending_jobs"],
            "publisher_failed_or_uncertain": operations["publisher_uncertain_jobs"],
            "publisher_failed": db.scalar(select(func.count(Article.id)).where(Article.publication_status == "PUBLISH_FAILED")) or 0,
        },
        "last_collection_at": operations["last_collection_at"],
        "latest_collection": {
            "status": latest_collection.status if latest_collection else "NO_HISTORY",
            "finished_at": latest_collection.finished_at.isoformat() if latest_collection and latest_collection.finished_at else None,
            "new_items": int(collection_summary.get("added", 0) or 0),
            "duplicates": int(collection_summary.get("duplicates", 0) or 0),
            "failures": int(collection_summary.get("failures", 0) or 0),
        },
        "latest_generation": {
            "status": latest_generation.status if latest_generation else "NO_HISTORY",
            "created_at": latest_generation.created_at.isoformat() if latest_generation else None,
        },
        "last_generation_success_at": operations["last_generation_success_at"],
        "backup": {
            "last_success_at": operations["backup_last_success_at"],
            "last_failure_at": operations["backup_last_failure_at"],
            "next_scheduled_at": next_backup.isoformat() if os.environ.get("BLOGPILOT_BACKUP_TIMER_ENABLED") == "1" else None,
        },
        "recent_events": [
            {"kind": event.kind, "severity": event.severity, "occurred_at": event.occurred_at.isoformat()}
            for event in events
        ],
        "admin_action_required": bool(events) or operations["worker_status"] != "online",
        "update": release_summary,
    }


def _timestamp(value: datetime) -> float:
    moment = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return moment.timestamp()


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/ready")
def ready(db: Session = Depends(get_db)):  # noqa: B008
    db.execute(text("SELECT 1"))
    return {"status": "ready", "database": "ok"}


@router.get("/api/v1/system/status", response_model=SystemStatus)
def system_status(request: Request, db: Session = Depends(get_db)):  # noqa: B008
    db.execute(text("SELECT 1"))
    cfg = get_settings()
    scheduler = getattr(request.app.state, "collection_scheduler", None) if request else None
    operations = operations_snapshot(db, scheduler_running=bool(scheduler and scheduler.running))
    return SystemStatus(
        version=APP_VERSION,
        service="ok",
        database="ok",
        ai_provider=cfg.ai_provider,
        scheduler_enabled=operations["collection_enabled"],
        auto_publish=cfg.auto_publish,
        external_ai_enabled=cfg.ai_external_requests_enabled,
        **operations,
    )


@router.get("/api/v1/monitoring/status")
def monitoring_status(request: Request, db: Session = Depends(get_db)):  # noqa: B008
    db.execute(text("SELECT 1"))
    scheduler = getattr(request.app.state, "collection_scheduler", None)
    operations = operations_snapshot(db, scheduler_running=bool(scheduler and scheduler.running))
    open_events = list(db.scalars(select(OperationalEvent).where(
        OperationalEvent.status == "OPEN"
    ).order_by(OperationalEvent.occurred_at.desc()).limit(50)))
    backup_events = list(db.scalars(select(OperationalEvent).where(
        OperationalEvent.kind.in_(["BACKUP_SUCCEEDED", "BACKUP_FAILED"])
    ).order_by(OperationalEvent.occurred_at.desc()).limit(2)))
    last_backup_success = next((event for event in backup_events if event.kind == "BACKUP_SUCCEEDED"), None)
    last_backup_failure = next((event for event in backup_events if event.kind == "BACKUP_FAILED"), None)
    backup_timer_enabled = os.environ.get("BLOGPILOT_BACKUP_TIMER_ENABLED", "0") == "1"
    now_kst = datetime.now(ZoneInfo("Asia/Seoul"))
    next_backup = now_kst.replace(hour=4, minute=30, second=0, microsecond=0)
    if next_backup <= now_kst:
        next_backup += timedelta(days=1)
    return {
        "service": "ok", "database": "ok", "version": APP_VERSION,
        "uptime_seconds": max(0, int((datetime.now(UTC) - SERVICE_STARTED_AT).total_seconds())),
        "automation_paused": operations.get("automation_paused", False),
        "operations": operations,
        "backup": {
            "status": backup_events[0].kind if backup_events else "UNKNOWN",
            "last_success_at": last_backup_success.occurred_at.isoformat() if last_backup_success else None,
            "last_failure_at": last_backup_failure.occurred_at.isoformat() if last_backup_failure else None,
            "size_bytes": int(last_backup_success.details.partition("=")[2])
                if last_backup_success and last_backup_success.details.startswith("size_bytes=") else None,
            "integrity": "ok" if last_backup_success else None,
            "timer_enabled": backup_timer_enabled,
            "next_scheduled_at": next_backup.isoformat() if backup_timer_enabled else None,
        },
        "events": [{"type": event.kind, "severity": event.severity,
                    "status": event.status, "related_job_id": event.related_job_id,
                    "occurred_at": event.occurred_at.isoformat(), "details": event.details}
                   for event in open_events],
        "admin_action_required": bool(open_events) or operations["worker_status"] != "online",
    }


@router.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):  # noqa: B008
    db.execute(text("SELECT 1"))
    seed_feeds(db)
    sources = list(db.scalars(select(SourceItem).order_by(SourceItem.published_at.desc(), SourceItem.id.desc()).limit(100)))
    now = datetime.now(UTC)
    cutoff = now - timedelta(hours=72)
    recent_ids = {
        item.id
        for item in sources
        if item.published_at
        and cutoff
        <= (item.published_at.replace(tzinfo=UTC) if item.published_at.tzinfo is None else item.published_at)
        <= now
    }
    period = request.query_params.get("period", "72h")
    sort = request.query_params.get("sort", "recommended")
    source_filter = request.query_params.get("source", "")
    category_filter = request.query_params.get("category", "")
    if period not in {"24h", "72h", "all"}:
        period = "72h"
    if sort not in {"recommended", "latest", "source", "category"}:
        sort = "recommended"
    source_rows = []
    for item in sources:
        if source_filter and item.source_name != source_filter:
            continue
        if category_filter and item.category != category_filter:
            continue
        moment = item.published_at or item.collected_at
        moment = moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)
        if period != "all" and now - moment > timedelta(hours=24 if period == "24h" else 72):
            continue
        recommendation = recommendation_data(db, item, now=now)
        if recommendation["duplicate_blocked"]:
            continue
        source_rows.append({"item": item, **recommendation})
    if sort == "recommended":
        source_rows.sort(key=lambda row: (-row["recommendation_score"], -_timestamp(row["item"].published_at or row["item"].collected_at)))
    elif sort == "latest":
        source_rows.sort(key=lambda row: -_timestamp(row["item"].published_at or row["item"].collected_at))
    elif sort == "source":
        source_rows.sort(key=lambda row: (row["item"].source_name.casefold(), row["item"].title.casefold()))
    else:
        source_rows.sort(key=lambda row: (row["item"].category.casefold(), row["item"].title.casefold()))
    articles = list(db.scalars(select(Article).order_by(Article.created_at.desc()).limit(10)))
    jobs = list(db.scalars(select(GenerationJob).order_by(GenerationJob.created_at.desc()).limit(5)))
    scheduler = getattr(request.app.state, "collection_scheduler", None)
    operations = operations_snapshot(db, scheduler_running=bool(scheduler and scheduler.running))
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "version": APP_VERSION,
            "settings": get_settings(),
            "database_status": "정상",
            "sources": sources,
            "source_rows": source_rows[:30],
            "top_recommendations": source_rows[:5],
            "selected_period": period,
            "selected_sort": sort,
            "selected_source": source_filter,
            "selected_category": category_filter,
            "source_names": sorted({item.source_name for item in sources}),
            "categories": sorted({item.category for item in sources if item.category}),
            "recent_ids": recent_ids,
            "feed_options": FEEDS,
            "articles": articles,
            "jobs": jobs,
            "operations": operations,
            "csrf_token": request.state.csrf_token,
        },
    )
