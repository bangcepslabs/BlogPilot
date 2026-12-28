"""Test-only publication result recording. Never represents a real Tistory post."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.article import Article, ArticleStatus
from app.models.records import PublicationLog
from app.services.publishing import PublicationBlocked, PublicationMode, PublicationStatus


def record_mock_result(
    db: Session, article: Article, *, mode: PublicationMode, url: str, title: str,
    now: datetime | None = None,
) -> PublicationStatus:
    """Persist a distinct simulation state after the isolated browser fixture succeeds."""
    if get_settings().app_env != "test":
        raise PublicationBlocked("Mock publishing is available only in the test environment")
    if mode not in {PublicationMode.AUTO_PRIVATE, PublicationMode.AUTO_PUBLIC}:
        raise PublicationBlocked("A simulated automatic mode is required")
    moment = now or datetime.now(UTC)
    moment = moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)
    if db.get_bind().dialect.name == "sqlite":
        # A no-op write obtains SQLite's single-writer lock before the daily count.
        # Unlike BEGIN IMMEDIATE, this also works inside an existing SQLAlchemy session transaction.
        db.execute(
            update(Article)
            .where(Article.id == article.id)
            .values(updated_at=Article.updated_at)
        )
    parsed = urlsplit(url)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost"}
        or not parsed.path.startswith("/mock-post/")
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        raise PublicationBlocked("A loopback mock result URL is required")
    from app.services.research.auto_approval import has_automatic_approval

    if article.status != ArticleStatus.APPROVED or (
        article.fact_checked_at is None and not has_automatic_approval(db, article)
    ):
        raise PublicationBlocked("Administrator approval and source comparison are required")
    if article.publication_status not in {
        PublicationStatus.PUBLISH_PENDING.value, PublicationStatus.PUBLISHING.value
    }:
        raise PublicationBlocked("The article is not awaiting a single publication result")
    if title.strip() != article.title.strip():
        raise PublicationBlocked("The mock page title differs from the current manuscript")
    if db.scalar(select(Article.id).where(Article.id != article.id, Article.publication_url == url)):
        raise PublicationBlocked("The mock result URL is already recorded")

    if mode == PublicationMode.AUTO_PUBLIC:
        kst = ZoneInfo("Asia/Seoul")
        day = moment.astimezone(kst).date()
        start = datetime.combine(day, time.min, tzinfo=kst).astimezone(UTC)
        end = start + timedelta(days=1)
        used = db.scalar(
            select(PublicationLog.id).where(
                PublicationLog.outcome.in_(["PUBLISHED", PublicationStatus.SIMULATED_PUBLIC_PUBLISHED.value]),
                PublicationLog.created_at >= start,
                PublicationLog.created_at < end,
            ).limit(1)
        )
        if used is not None:
            raise PublicationBlocked("KST 기준 하루 자동 공개 발행 한도 1건에 도달했습니다")

    status = (
        PublicationStatus.SIMULATED_PRIVATE_REGISTERED
        if mode == PublicationMode.AUTO_PRIVATE
        else PublicationStatus.SIMULATED_PUBLIC_PUBLISHED
    )
    article.publication_status = status.value
    article.publication_url = url
    article.published_title = title.strip()
    article.publication_confirmed_at = moment
    db.add(PublicationLog(article_id=article.id, outcome=status.value,
                          details="TEST_ONLY: isolated loopback mock editor; no Tistory request",
                          created_at=moment))
    return status
