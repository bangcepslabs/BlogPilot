from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.models.article import Article
from app.models.records import GenerationJob, SourceItem
from app.schemas.system import SystemStatus
from app.services.research.feeds import FEEDS, seed_feeds

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/ready")
def ready(db: Session = Depends(get_db)):  # noqa: B008
    db.execute(text("SELECT 1"))
    return {"status": "ready", "database": "ok"}


@router.get("/api/v1/system/status", response_model=SystemStatus)
def system_status(db: Session = Depends(get_db)):  # noqa: B008
    db.execute(text("SELECT 1"))
    cfg = get_settings()
    return SystemStatus(
        version="0.1.0",
        service="ok",
        database="ok",
        ai_provider=cfg.ai_provider,
        scheduler_enabled=cfg.scheduler_enabled,
        auto_publish=cfg.auto_publish,
        external_ai_enabled=cfg.ai_external_requests_enabled,
    )


@router.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):  # noqa: B008
    db.execute(text("SELECT 1"))
    seed_feeds(db)
    sources = list(db.scalars(select(SourceItem).order_by(SourceItem.published_at.desc(), SourceItem.id.desc()).limit(20)))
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
    articles = list(db.scalars(select(Article).order_by(Article.created_at.desc()).limit(10)))
    jobs = list(db.scalars(select(GenerationJob).order_by(GenerationJob.created_at.desc()).limit(5)))
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "version": "0.1.0",
            "settings": get_settings(),
            "database_status": "정상",
            "sources": sources,
            "recent_ids": recent_ids,
            "feed_options": FEEDS,
            "articles": articles,
            "jobs": jobs,
            "csrf_token": request.state.csrf_token,
        },
    )
