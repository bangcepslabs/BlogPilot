"""Fail-closed automatic editorial gate; never writes a human fact-check timestamp."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.article import Article, ArticleStatus
from app.models.records import ArticleRevision, ValidationResult
from app.services.article_history import record_article_history


def automatic_approval_checks(article: Article, details: dict) -> dict:
    """Check an explicit machine evidence envelope; exact source quotes are required."""
    excerpt = details.get("source_excerpt")
    source_url = details.get("source_url")
    citations = details.get("citation_issues", [])
    base_check = details
    claims = details.get("fact_claims")
    title_body_match = bool(article.title.strip()) and re.sub(
        r"\s+", " ", article.title.casefold()
    ) in re.sub(r"\s+", " ", article.body.casefold())
    claim_results = []
    if isinstance(claims, list):
        for claim in claims:
            text = str(claim.get("claim", "")).strip() if isinstance(claim, dict) else ""
            quote = str(claim.get("source_quote", "")).strip() if isinstance(claim, dict) else ""
            supported = bool(text and quote and quote in (excerpt or "") and text in quote)
            claim_results.append({"claim_present": bool(text), "source_quote_present": bool(quote), "supported": supported})

    checks = {
        "official_source_accessed": bool(source_url and excerpt and len(excerpt.strip()) >= 80),
        "official_citation_present": bool(source_url) and not citations,
        "title_body_match": title_body_match,
        "duplicate_checks_passed": not base_check.get("quality_issues"),
        "content_validation_passed": base_check.get("quality_status") == "PASSED"
        and not base_check.get("fact_issues"),
        "fact_claims_present": bool(claim_results),
        "all_fact_claims_supported_by_exact_source_quote": bool(claim_results)
        and all(result["supported"] for result in claim_results),
    }
    return {
        "method": "exact_official_source_quote_v1",
        "status": "PASSED" if all(checks.values()) else "BLOCKED",
        "checks": checks,
        "claim_results": claim_results,
        "checked_at": datetime.now(UTC).isoformat(),
        "human_fact_check_recorded": False,
        "limitations": "Automated evidence matching is not a human fact-check and cannot prove claim-list completeness.",
    }


def apply_automatic_approval(db: Session, article: Article) -> bool:
    """Approve only when enabled and every conservative machine check passes."""
    if not get_settings().auto_approval_enabled:
        return False
    if article.status != ArticleStatus.REVIEW_PENDING or article.deleted_at is not None:
        return False
    validation = db.scalar(
        select(ValidationResult)
        .where(ValidationResult.article_id == article.id)
        .order_by(ValidationResult.id.desc())
        .limit(1)
    )
    if validation is None:
        return False
    try:
        details = json.loads(validation.details)
    except (TypeError, ValueError):
        return False
    result = automatic_approval_checks(article, details)
    details["automatic_approval"] = result
    validation.details = json.dumps(details, ensure_ascii=False)
    if result["status"] != "PASSED":
        return False
    article.status = ArticleStatus.APPROVED
    article.approved_at = datetime.now(UTC)
    # fact_checked_at intentionally stays NULL: this is a machine result, not a human act.
    record_article_history(db, article, "AUTO_APPROVED_AUTOMATED")
    return True


def has_automatic_approval(db: Session, article: Article) -> bool:
    if article.fact_checked_at is not None or article.status != ArticleStatus.APPROVED:
        return False
    revision = db.scalar(
        select(ArticleRevision.id)
        .where(
            ArticleRevision.article_id == article.id,
            ArticleRevision.action == "AUTO_APPROVED_AUTOMATED",
        )
        .limit(1)
    )
    if revision is None:
        return False
    validation = db.scalar(
        select(ValidationResult)
        .where(ValidationResult.article_id == article.id)
        .order_by(ValidationResult.id.desc())
        .limit(1)
    )
    if validation is None:
        return False
    try:
        return json.loads(validation.details).get("automatic_approval", {}).get("status") == "PASSED"
    except (TypeError, ValueError, AttributeError):
        return False
