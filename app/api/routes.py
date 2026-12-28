import os
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.models.article import Article
from app.models.records import GenerationJob, OperationalEvent, SourceItem
from app.schemas.system import SystemStatus
from app.services.operations import operations_snapshot
from app.services.research.feeds import FEEDS, seed_feeds
from app.services.research.recommendations import recommendation_data
from app.version import APP_VERSION

router = APIRouter()
SERVICE_STARTED_AT = datetime.now(UTC)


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
