"""Recheck an article against its saved generation output and official evidence."""

from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.article import Article
from app.models.records import ArticleSource, GenerationJob, SourceItem, ValidationResult
from app.services.article_history import record_article_history
from app.services.research.auto_approval import evaluate_fact_claims
from app.services.research.content_checks import check_draft


def manuscript_hash(article: Article, citations: list[str]) -> str:
    payload = [
        article.title, article.body, article.meta_description, article.category,
        article.tags or [], citations,
    ]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode("utf-8")).hexdigest()


def _json_object(value: str) -> dict:
    try:
        normalized = value.strip()
        if normalized.startswith("```"):
            normalized = normalized.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        parsed = json.loads(normalized)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _source_urls(citations: list[str]) -> set[str]:
    urls = set()
    for citation in citations:
        _label, separator, url = citation.partition(" | ")
        if separator and url.strip():
            urls.add(url.strip())
    return urls


def _find_generation_job(
    db: Session, report: dict, source: SourceItem | None, article: Article, citations: list[str]
) -> tuple[GenerationJob | None, dict]:
    job_id = report.get("generation_job_id")
    if isinstance(job_id, int):
        job = db.get(GenerationJob, job_id)
        return job, _json_object(job.output) if job is not None else {}
    if source is None:
        return None, {}
    jobs = list(db.scalars(
        select(GenerationJob)
        .where(GenerationJob.source_item_id == source.id)
        .order_by(GenerationJob.id.desc())
        .limit(100)
    ))
    for job in jobs:
        payload = _json_object(job.output)
        if _same_generated_manuscript(article, payload, citations):
            return job, payload
    return (jobs[0], _json_object(jobs[0].output)) if jobs else (None, {})


def _same_generated_manuscript(article: Article, payload: dict, citations: list[str]) -> bool:
    if not payload:
        return False
    generated_sources = payload.get("official_sources")
    return (
        payload.get("title") == article.title
        and payload.get("body_markdown") == article.body
        and payload.get("seo_description") == article.meta_description
        and payload.get("category") == article.category
        and payload.get("tags") == (article.tags or [])
        and isinstance(generated_sources, list)
        and set(generated_sources) == _source_urls(citations)
    )


def revalidate_edited_article(db: Session, article: Article) -> dict:
    previous = db.scalar(
        select(ValidationResult).where(ValidationResult.article_id == article.id)
        .order_by(ValidationResult.id.desc()).limit(1)
    )
    if previous is None:
        article.validation_status = "MANUAL_REVIEW_REQUIRED"
        return {"fact_issues": ["이전 검증 결과가 없어 저장된 근거로 재검증할 수 없다."], "fact_claims": []}

    prior_report = _json_object(previous.details)
    citations = list(
        db.scalars(select(ArticleSource.citation).where(ArticleSource.article_id == article.id))
    )
    current_hash = manuscript_hash(article, citations)
    previous_revalidation = prior_report.get("revalidation")
    if isinstance(previous_revalidation, dict) and previous_revalidation.get("manuscript_sha256") == current_hash:
        article.validation_status = previous.result
        return prior_report

    source_url = str(prior_report.get("source_url", ""))
    source = db.scalar(select(SourceItem).where(SourceItem.url == source_url).limit(1)) if source_url else None
    job, job_output = _find_generation_job(db, prior_report, source, article, citations)
    job_snapshot = _json_object(job.evidence_snapshot) if job is not None else {}
    evidence = str(job_snapshot.get("page_excerpt", "") or prior_report.get("source_excerpt", ""))
    citation_matches = bool(source_url and source_url in _source_urls(citations))
    same_generated_manuscript = _same_generated_manuscript(article, job_output, citations)

    fact_issues: list[str] = []
    quality_issues: list[str] = []
    claim_results: list[dict] = []
    source_valid = source is not None and bool(evidence) and citation_matches
    if not source_valid:
        article.validation_status = "SOURCE_UNAVAILABLE"
        fact_issues.append("저장된 공식 원문 근거나 게시글 출처를 현재 원고와 대조할 수 없다.")
        check: dict = {"quality_status": "NEEDS_REVIEW", "quality_issues": []}
    else:
        draft = SimpleNamespace(
            title=article.title,
            body_markdown=article.body,
            seo_description=article.meta_description,
            category=article.category,
            tags=article.tags or [],
            official_sources=[source_url],
        )
        check = check_draft(db, draft, source, evidence, exclude_article_id=article.id)
        fact_issues.extend(check["fact_issues"])
        quality_issues.extend(check["quality_issues"])
        if not same_generated_manuscript:
            fact_issues.append(
                "원고가 저장된 생성 결과와 달라 기존 사실 주장 목록을 재사용하지 않았다. 관리자 원문 대조가 필요하다."
            )
        else:
            saved_claims = prior_report.get("fact_claims")
            generated_claims = job_output.get("fact_claims")
            if not isinstance(saved_claims, list) or not saved_claims or saved_claims != generated_claims:
                fact_issues.append("검증 결과와 저장된 생성 결과의 사실 주장 목록이 일치하지 않는다.")
            else:
                claim_results, all_supported = evaluate_fact_claims(saved_claims, evidence)
                if not all_supported:
                    fact_issues.append("저장된 사실 주장 중 원문 인용 또는 다국어 근거 연결을 확인할 수 없는 항목이 있다.")
        article.validation_status = (
            "NEEDS_REVIEW" if fact_issues or quality_issues else "AUTOMATED_CHECKS_PASSED"
        )

    report = {
        **check,
        "fact_status": "NEEDS_REVIEW" if fact_issues else "IDENTIFIERS_MATCHED_MANUAL_REVIEW_REQUIRED",
        "fact_issues": fact_issues,
        "quality_issues": quality_issues,
        "fact_claims": prior_report.get("fact_claims", []) if same_generated_manuscript else [],
        "fact_claim_results": claim_results,
        "source_url": source_url,
        "source_excerpt": evidence[:8000],
        "generation_job_id": job.id if job is not None else None,
        "manuscript_sha256": current_hash,
        "revalidation": {
            "method": "saved_generation_evidence_v1",
            "manuscript_sha256": current_hash,
            "same_as_generation_output": same_generated_manuscript,
            "ai_calls": 0,
            "human_fact_check_recorded": False,
            "automatic_semantic_entailment": False,
            "note": "기계적 근거 대조는 관리자 직접 팩트체크를 대신하지 않으며, 사실 주장 누락 여부를 완전히 보장하지 않는다.",
        },
    }
    db.add(ValidationResult(
        article_id=article.id,
        result=article.validation_status,
        details=json.dumps(report, ensure_ascii=False),
    ))
    record_article_history(db, article, "REVALIDATED_AUTOMATED")
    return report
