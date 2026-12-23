"""Test-only publication result recording. Never represents a real Tistory post."""

from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.article import Article, ArticleStatus
from app.models.records import PublicationLog
from app.services.publishing import PublicationBlocked, PublicationMode, PublicationStatus


def record_mock_result(
    db: Session, article: Article, *, mode: PublicationMode, url: str, title: str
) -> PublicationStatus:
    """Persist a distinct simulation state after the isolated browser fixture succeeds."""
    if get_settings().app_env != "test":
        raise PublicationBlocked("Mock publishing is available only in the test environment")
    if mode not in {PublicationMode.AUTO_PRIVATE, PublicationMode.AUTO_PUBLIC}:
        raise PublicationBlocked("A simulated automatic mode is required")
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
    if article.status != ArticleStatus.APPROVED or article.fact_checked_at is None:
        raise PublicationBlocked("Administrator approval and source comparison are required")
    if article.publication_status not in {
        PublicationStatus.PUBLISH_PENDING.value, PublicationStatus.PUBLISHING.value
    }:
        raise PublicationBlocked("The article is not awaiting a single publication result")
    if title.strip() != article.title.strip():
        raise PublicationBlocked("The mock page title differs from the current manuscript")
    if db.scalar(select(Article.id).where(Article.id != article.id, Article.publication_url == url)):
        raise PublicationBlocked("The mock result URL is already recorded")

    status = (
        PublicationStatus.SIMULATED_PRIVATE_REGISTERED
        if mode == PublicationMode.AUTO_PRIVATE
        else PublicationStatus.SIMULATED_PUBLIC_PUBLISHED
    )
    article.publication_status = status.value
    article.publication_url = url
    article.published_title = title.strip()
    article.publication_confirmed_at = datetime.now(UTC)
    db.add(PublicationLog(article_id=article.id, outcome=status.value,
                          details="TEST_ONLY: isolated loopback mock editor; no Tistory request"))
    return status
