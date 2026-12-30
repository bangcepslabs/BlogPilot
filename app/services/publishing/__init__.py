from __future__ import annotations

import enum
import html
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from typing import Protocol
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.article import Article, ArticleStatus
from app.models.records import ArticleSource, LegacyPost, PublicationLog
from app.services.markdown_export import markdown_to_safe_html
from app.services.research.auto_approval import has_automatic_approval
from app.services.research.recommendations import normalize_title, normalize_url


class PublicationStatus(str, enum.Enum):
    NOT_PUBLISHED = "NOT_PUBLISHED"
    PUBLISH_PENDING = "PUBLISH_PENDING"
    PUBLISHING = "PUBLISHING"
    PUBLISHED = "PUBLISHED"
    PRIVATE_REGISTERED = "PRIVATE_REGISTERED"
    DRAFT_SAVED = "DRAFT_SAVED"
    PUBLISH_FAILED = "PUBLISH_FAILED"
    PUBLISH_UNCERTAIN = "PUBLISH_UNCERTAIN"
    SIMULATED_PRIVATE_REGISTERED = "SIMULATED_PRIVATE_REGISTERED"
    SIMULATED_PUBLIC_PUBLISHED = "SIMULATED_PUBLIC_PUBLISHED"


class PublicationMode(str, enum.Enum):
    MANUAL = "MANUAL"
    AUTO_DRAFT = "AUTO_DRAFT"
    AUTO_PRIVATE = "AUTO_PRIVATE"
    AUTO_PUBLIC = "AUTO_PUBLIC"


ATTENDED_QUEUE_MARKER = "PLAYWRIGHT_QUEUED: attended official-editor input only; no save or publish"
ATTENDED_CLAIMED_MARKER = "PLAYWRIGHT_CLAIMED: no save or publish"
AUTOMATIC_QUEUE_PREFIX = "AUTO_PUBLICATION_QUEUED:"


class PublicationBlocked(ValueError):
    """A publication transition is unsafe or requires more operator confirmation."""


@dataclass(frozen=True)
class PublisherPayload:
    title: str
    body_html: str
    category: str
    tags: tuple[str, ...]
    status: PublicationStatus


class Publisher(Protocol):
    def prepare(self, article: Article, citations: list[str]) -> PublisherPayload: ...


def _body_with_citations(article: Article, citations: list[str]) -> str:
    body_html = _tistory_compatible_html(markdown_to_safe_html(article.body))
    return body_html + safe_citations_html(citations, existing_html=body_html)


class _HrefCollector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.urls: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "a":
            return
        href = dict(attrs).get("href") or ""
        normalized = normalize_url(html.unescape(href))
        if normalized:
            self.urls.add(normalized)


def safe_citations_html(citations: list[str], *, existing_html: str = "") -> str:
    """Render unique safe citations, omitting links already present in body HTML."""
    links = _HrefCollector()
    links.feed(existing_html)
    seen_urls = set(links.urls)
    safe_citations = []
    for citation in citations:
        label, separator, url = citation.partition(" | ")
        try:
            parsed = urlsplit(url)
        except ValueError:
            parsed = None
        if (
            not separator
            or parsed is None
            or parsed.scheme.lower() != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            safe_citations.append(f"<li>{_escape(label if separator else citation)}</li>")
            continue
        normalized = normalize_url(url)
        if normalized and normalized in seen_urls:
            continue
        if normalized:
            seen_urls.add(normalized)
        safe_citations.append(
            f'<li><a href="{_escape(url)}" rel="noopener noreferrer">{_escape(label)}</a></li>'
        )
    if safe_citations:
        return "\n<h2>공식 출처</h2>\n<ul>" + "".join(safe_citations) + "</ul>"
    return ""


def _tistory_compatible_html(body_html: str) -> str:
    """Use table cells supported by the observed Tistory basic-editor paste DOM."""
    def convert_header(match: re.Match[str]) -> str:
        header_cells = re.sub(
            r"<th>(.*?)</th>", r"<td><strong>\1</strong></td>", match.group(1), flags=re.DOTALL
        )
        return f"<tbody><tr>{header_cells}</tr>"

    return re.sub(
        r"<thead><tr>(.*?)</tr></thead><tbody>",
        convert_header,
        body_html,
        flags=re.DOTALL,
    )


def _escape(value: str) -> str:
    import html

    return html.escape(value, quote=True)


class ManualPublisher:
    """Prepare safe clipboard content; never connects to Tistory or changes a remote post."""

    def prepare(self, article: Article, citations: list[str]) -> PublisherPayload:
        return PublisherPayload(
            title=article.title,
            body_html=_body_with_citations(article, citations),
            category=article.category,
            tags=tuple(article.tags or []),
            status=PublicationStatus.PUBLISH_PENDING,
        )


class MockPublisher(ManualPublisher):
    """Test-only adapter with the same deterministic output as the manual publisher."""


def _append_log(db: Session, article: Article, outcome: PublicationStatus, details: str) -> None:
    db.add(PublicationLog(article_id=article.id, outcome=outcome.value, details=details[:1000]))


def mark_publication_uncertain(db: Session, article: Article, details: str) -> None:
    current = PublicationStatus(article.publication_status or PublicationStatus.NOT_PUBLISHED.value)
    if current not in {PublicationStatus.PUBLISH_PENDING, PublicationStatus.PUBLISHING}:
        return
    article.publication_status = PublicationStatus.PUBLISH_UNCERTAIN.value
    article.publication_url = None
    _append_log(db, article, PublicationStatus.PUBLISH_UNCERTAIN, details)


def prepare_manual_publication(
    db: Session,
    article: Article,
    *,
    publisher: Publisher | None = None,
    retry_failed: bool = False,
) -> PublisherPayload:
    if article.deleted_at is not None:
        raise PublicationBlocked("삭제된 게시글은 티스토리 작성에 사용할 수 없다.")
    if article.status != ArticleStatus.APPROVED:
        raise PublicationBlocked("편집 승인이 완료된 게시글만 준비할 수 있다.")
    if article.fact_checked_at is None and not has_automatic_approval(db, article):
        raise PublicationBlocked("관리자가 원문 대조를 확인해야 한다.")
    if article.validation_status in {"NEEDS_REVIEW", "SOURCE_UNAVAILABLE", "VALIDATION_FAILED"}:
        raise PublicationBlocked("자동 검증에서 확인되지 않은 항목이 있어 발행 대기열에 넣을 수 없다.")

    state = PublicationStatus(article.publication_status or PublicationStatus.NOT_PUBLISHED.value)
    retrying_failure = state == PublicationStatus.PUBLISH_FAILED and retry_failed
    if state != PublicationStatus.NOT_PUBLISHED and not retrying_failure:
        raise PublicationBlocked("이미 준비했거나 결과 확인이 필요한 게시글이다. 중복 작성을 확인한다.")

    citations = list(
        db.scalars(select(ArticleSource.citation).where(ArticleSource.article_id == article.id))
    )
    payload = (publisher or ManualPublisher()).prepare(article, citations)
    article.publication_status = PublicationStatus.PUBLISH_PENDING.value
    article.publication_url = None
    _append_log(
        db,
        article,
        PublicationStatus.PUBLISH_PENDING,
        "수동 입력용 HTML을 준비했다. 티스토리로 원격 전송하거나 발행하지 않았다.",
    )
    return payload


def published_title_duplicates(db: Session, article: Article) -> list[dict[str, str | int | None]]:
    """Return exact normalized title matches as a warning, without deleting or blocking them."""
    normalized = normalize_title(article.title)
    if not normalized:
        return []
    duplicates: list[dict[str, str | int | None]] = []
    published = db.scalars(
        select(Article).where(
            Article.id != article.id,
            Article.publication_status == PublicationStatus.PUBLISHED.value,
        )
    )
    for existing in published:
        if normalize_title(existing.title) == normalized:
            duplicates.append({"title": existing.title, "url": existing.publication_url, "id": existing.id})
    legacy_posts = db.scalars(select(LegacyPost))
    for existing in legacy_posts:
        if existing.normalized_title == normalized:
            duplicates.append({"title": existing.title, "url": existing.url, "id": existing.id})
    return duplicates


def _valid_publication_url(value: str) -> bool:
    if not value or len(value) > 2000:
        return False
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return (
        parts.scheme.lower() in {"http", "https"}
        and bool(parts.hostname)
        and not parts.username
        and not parts.password
    )


def record_publication_result(
    db: Session,
    article: Article,
    *,
    outcome: str,
    publication_url: str = "",
    published_title: str = "",
    details: str = "",
) -> PublicationStatus:
    try:
        result = PublicationStatus(outcome)
    except ValueError as exc:
        raise PublicationBlocked("지원하지 않는 발행 상태다.") from exc
    if result not in {
        PublicationStatus.PUBLISHED,
        PublicationStatus.PRIVATE_REGISTERED,
        PublicationStatus.DRAFT_SAVED,
        PublicationStatus.PUBLISH_FAILED,
        PublicationStatus.PUBLISH_UNCERTAIN,
    }:
        raise PublicationBlocked("발행 결과 상태는 성공, 실패, 불명확 중에서 선택한다.")
    current = PublicationStatus(article.publication_status or PublicationStatus.NOT_PUBLISHED.value)
    if current not in {PublicationStatus.PUBLISH_PENDING, PublicationStatus.PUBLISHING, PublicationStatus.PUBLISH_UNCERTAIN}:
        raise PublicationBlocked("진행 중이거나 불명확한 게시 준비만 결과를 기록할 수 있다.")
    if result in {PublicationStatus.PUBLISHED, PublicationStatus.PRIVATE_REGISTERED}:
        if not _valid_publication_url(publication_url):
            raise PublicationBlocked("티스토리 등록 글의 HTTPS URL을 입력해야 한다.")
        parsed_url = urlsplit(publication_url)
        if parsed_url.scheme.lower() != "https" or not (parsed_url.hostname or "").lower().endswith(".tistory.com"):
            raise PublicationBlocked("티스토리 게시글 URL만 등록할 수 있다.")
        normalized_url = normalize_url(publication_url)
        existing_urls = db.scalars(
            select(Article.publication_url).where(
                Article.id != article.id,
                Article.publication_url.is_not(None),
            )
        )
        if any(normalize_url(existing_url) == normalized_url for existing_url in existing_urls):
            raise PublicationBlocked("다른 게시글에서 이미 등록한 발행 URL이다.")
        legacy_duplicate = db.scalar(
            select(LegacyPost.id).where(LegacyPost.normalized_url == normalized_url).limit(1)
        )
        if legacy_duplicate is not None:
            raise PublicationBlocked("기존 티스토리 게시글에 등록된 URL이다.")
        article.publication_url = publication_url
        if not published_title.strip() or published_title.strip().casefold() != article.title.strip().casefold():
            raise PublicationBlocked("공개 페이지에서 확인한 제목이 게시글 제목과 일치해야 한다.")
        if article.publication_status == PublicationStatus.PUBLISHED.value:
            raise PublicationBlocked("이미 완료로 기록된 게시글이다.")
        article.published_title = published_title.strip()[:500]
        article.publication_confirmed_at = datetime.now(UTC)
    elif result == PublicationStatus.DRAFT_SAVED:
        if published_title.strip() and published_title.strip().casefold() != article.title.strip().casefold():
            raise PublicationBlocked("임시저장 확인 제목이 게시글 제목과 일치해야 한다.")
        article.publication_url = None
        article.published_title = published_title.strip()[:500] or None
        article.publication_confirmed_at = datetime.now(UTC)
    else:
        if not details.strip():
            raise PublicationBlocked("실패 또는 결과 불명확의 이유를 기록해야 한다.")
        if len(details) > 1000:
            raise PublicationBlocked("결과 설명은 1,000자 이하여야 한다.")
        article.publication_url = None
        article.published_title = None
        article.publication_confirmed_at = None
    article.publication_status = result.value
    url_detail = (
        f"티스토리 결과 URL 확인: {publication_url}"
        if result in {PublicationStatus.PUBLISHED, PublicationStatus.PRIVATE_REGISTERED}
        else ""
    )
    _append_log(db, article, result, " ".join(part for part in (details.strip(), url_detail) if part))
    return result


def mark_fact_checked(db: Session, article: Article) -> None:
    if article.status != ArticleStatus.APPROVED:
        raise PublicationBlocked("편집 승인 후 원문 대조 확인을 기록한다.")
    has_source = db.scalar(
        select(ArticleSource.id).where(ArticleSource.article_id == article.id).limit(1)
    )
    if has_source is None:
        raise PublicationBlocked("공식 출처를 등록한 후 원문을 대조한다.")
    article.fact_checked_at = datetime.now(UTC)


def queue_direct_editor_entry(db: Session, article: Article) -> None:
    """Queue exactly one attended Playwright run for an approved, fact-checked post."""
    if article.status != ArticleStatus.APPROVED or (
        article.fact_checked_at is None and not has_automatic_approval(db, article)
    ):
        raise PublicationBlocked("관리자 승인과 원문 대조 확인이 필요하다.")
    if article.validation_status in {"NEEDS_REVIEW", "SOURCE_UNAVAILABLE", "VALIDATION_FAILED"}:
        raise PublicationBlocked("자동 검증에서 확인되지 않은 항목이 있어 발행 대기열에 넣을 수 없다.")
    if article.deleted_at is not None:
        raise PublicationBlocked("삭제된 게시글은 에디터로 보낼 수 없다.")
    if article.publication_status != PublicationStatus.PUBLISH_PENDING.value:
        raise PublicationBlocked("게시글 작성 준비를 하고 이전 입력 결과를 먼저 확인한다.")
    if db.scalar(
        select(Article.id)
        .where(Article.publication_status == PublicationStatus.PUBLISHING.value)
        .limit(1)
    ) is not None:
        raise PublicationBlocked("다른 티스토리 에디터 입력 요청이 대기 또는 실행 중이다.")
    article.publication_status = PublicationStatus.PUBLISHING.value
    _append_log(
        db,
        article,
        PublicationStatus.PUBLISHING,
        ATTENDED_QUEUE_MARKER,
    )
