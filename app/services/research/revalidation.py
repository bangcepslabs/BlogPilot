"""Recheck an edited draft against its stored official-page evidence."""

import hashlib
import json
from datetime import UTC, datetime
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.article import Article
from app.models.records import ArticleSource, SourceItem, ValidationResult
from app.services.research.content_checks import check_draft


def manuscript_hash(article: Article, citations: list[str]) -> str:
    payload = [
        article.title, article.body, article.meta_description, article.category,
        article.tags or [], citations,
    ]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode("utf-8")).hexdigest()


def revalidate_edited_article(db: Session, article: Article) -> None:
    previous = db.scalar(
        select(ValidationResult).where(ValidationResult.article_id == article.id)
        .order_by(ValidationResult.id.desc()).limit(1)
    )
    if previous is None:
        article.validation_status = "MANUAL_REVIEW_REQUIRED"
        return
    try:
        prior_report = json.loads(previous.details)
    except (TypeError, ValueError):
        prior_report = {}
    if not isinstance(prior_report, dict):
        prior_report = {}
    source_url = prior_report.get("source_url", "")
    citations = list(
        db.scalars(select(ArticleSource.citation).where(ArticleSource.article_id == article.id))
    )
    source = db.scalar(select(SourceItem).where(SourceItem.url == source_url).limit(1))
    evidence = prior_report.get("source_excerpt", "")
    if source is None or not evidence or not any(
        citation.partition(" | ")[2].strip() == source_url for citation in citations
    ):
        article.validation_status = "SOURCE_UNAVAILABLE"
        report = {"fact_issues": ["기존 공식 원문 증거 또는 출처가 현재 원고와 일치하지 않음"]}
    else:
        draft = SimpleNamespace(
            title=article.title, body_markdown=article.body,
            seo_description=article.meta_description, category=article.category,
            tags=article.tags or [], official_sources=[source_url],
        )
        report = check_draft(db, draft, source, evidence, exclude_article_id=article.id)
        article.validation_status = (
            "NEEDS_REVIEW" if report["fact_issues"] or report["quality_issues"]
            else "AUTOMATED_CHECKS_PASSED"
        )
        report.update(source_url=source_url, source_excerpt=evidence)
    report.update(
        manuscript_sha256=manuscript_hash(article, citations),
        checked_at=datetime.now(UTC).isoformat(),
        note="자동 식별자 검사는 관리자 원문 대조를 대체하지 않음",
    )
    db.add(ValidationResult(
        article_id=article.id, result=article.validation_status,
        details=json.dumps(report, ensure_ascii=False),
    ))
