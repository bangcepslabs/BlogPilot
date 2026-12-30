import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.models.article import Article, ArticleStatus
from app.models.records import (
    ArticleSource,
    GenerationJob,
    PublicationLog,
    SourceItem,
    ValidationResult,
)
from app.services.research.auto_approval import automatic_approval_checks
from app.services.research.content_checks import check_draft
from app.services.research.revalidation import revalidate_edited_article


def _draft(body: str, title: str = "SPIRE 기술 검증 가이드"):
    return SimpleNamespace(
        title=title,
        body_markdown=body,
        seo_description="공식 원문에 기반해 SPIRE 서명 알고리즘의 기술 검증 방법과 주의사항을 구체적으로 정리한다.",
        category="보안",
        tags=["보안", "SPIRE", "서명", "검증", "알고리즘"],
        official_sources=["https://example.org/official"],
    )


def _source(db, excerpt: str) -> SourceItem:
    source = SourceItem(
        source_name="CNCF Blog", title="SPIRE signing algorithm guidance",
        url="https://example.org/official", category="보안",
        published_at=datetime(2026, 12, 25, tzinfo=UTC), collected_at=datetime.now(UTC),
    )
    db.add(source)
    db.flush()
    return source


@pytest.mark.parametrize(
    "claim_date",
    ["December 25, 2026", "2026년 12월 25일", "2026/12/25", "2026-12-25"],
)
def test_equivalent_date_formats_match_official_evidence(db_session_factory, claim_date):
    with db_session_factory() as db:
        source = _source(db, "The announcement was published on December 25, 2026.")
        report = check_draft(
            db, _draft(f"## 날짜\n\n공식 자료의 날짜는 {claim_date}이다."), source,
            "The announcement was published on December 25, 2026.",
        )
        assert report["fact_issues"] == []


def test_different_or_invalid_dates_remain_unconfirmed(db_session_factory):
    with db_session_factory() as db:
        source = _source(db, "The announcement was published on December 25, 2026.")
        for value in ("2026-12-26", "2026-02-30"):
            report = check_draft(
                db, _draft(f"## 날짜\n\n공식 자료의 날짜는 {value}이다."), source,
                "The announcement was published on December 25, 2026.",
            )
            assert report["fact_issues"]


def test_markdown_link_url_date_is_not_a_body_fact_but_label_still_is_checked(db_session_factory):
    with db_session_factory() as db:
        source = _source(db, "The project documentation explains its signing algorithm.")
        url_only = check_draft(
            db, _draft("## 출처\n\n[공식 자료](https://example.org/releases/2026/12/25)"), source,
            "The project documentation explains its signing algorithm.",
        )
        label_date = check_draft(
            db, _draft("## 출처\n\n[2026/12/25](https://example.org/releases/latest)"), source,
            "The project documentation explains its signing algorithm.",
        )
        assert url_only["unconfirmed_identifiers"] == []
        assert label_date["unconfirmed_identifiers"]


def _claim_details(*, claim, translation, sentence, quote):
    excerpt = "Background. " + sentence + " Additional official details are available."
    return {
        "source_url": "https://example.org/official",
        "source_excerpt": excerpt,
        "citation_issues": [],
        "quality_status": "PASSED",
        "quality_issues": [],
        "fact_issues": [],
        "fact_claims": [{
            "claim": claim,
            "body_sentence": claim,
            "claim_translation": translation,
            "source_sentence": sentence,
            "source_quote": quote,
        }],
    }


def test_cross_language_claim_requires_exact_quote_and_aligned_translation():
    sentence = "SPIRE 1.17.0 may retire a signing algorithm."
    details = _claim_details(
        claim="SPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
        translation=sentence,
        sentence=sentence,
        quote=sentence,
    )
    result = automatic_approval_checks(
        SimpleNamespace(title="SPIRE 1.17.0", body=details["fact_claims"][0]["claim"]), details,
    )
    assert result["status"] == "PASSED"
    assert result["claim_results"][0]["source_quote_present"] is True
    assert result["claim_results"][0]["translation_aligned"] is True
    assert result["human_fact_check_recorded"] is False


def test_cross_language_claim_blocks_scope_overstatement_missing_from_english_evidence():
    sentence = "SPIRE 1.17.0 may retire a signing algorithm."
    details = _claim_details(
        claim="SPIRE 1.17.0은 모든 서명 알고리즘을 폐기할 수 있다.",
        translation=sentence,
        sentence=sentence,
        quote=sentence,
    )
    result = automatic_approval_checks(
        SimpleNamespace(title="SPIRE 1.17.0", body=details["fact_claims"][0]["claim"]), details,
    )
    assert result["status"] == "BLOCKED"
    assert "bilingual_concept_alignment_failed" in result["claim_results"][0]["failure_codes"]


@pytest.mark.parametrize(
    "changes",
    [
        {"quote": "This quote does not exist."},
        {"translation": "SPIRE 1.17.0 does not retire a signing algorithm."},
        {"translation": "Kubernetes 1.17.0 may retire a signing algorithm."},
        {"translation": "SPIRE 1.18.0 may retire a signing algorithm."},
        {"translation": "SPIRE 1.17.0 may retire a signing algorithm only after approval."},
        {"translation": "The support status is unknown."},
    ],
)
def test_cross_language_claim_blocks_quote_translation_identifier_or_condition_mismatch(changes):
    sentence = "SPIRE 1.17.0 may retire a signing algorithm."
    values = {
        "claim": "SPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
        "translation": sentence,
        "sentence": sentence,
        "quote": sentence,
    }
    values.update(changes)
    details = _claim_details(**values)
    result = automatic_approval_checks(
        SimpleNamespace(title="SPIRE 기술 검증", body="SPIRE 기술 검증에 관한 설명이다."), details,
    )
    assert result["status"] == "BLOCKED"
    assert result["claim_results"][0]["supported"] is False


def test_revalidation_uses_stored_generation_evidence_only_for_unchanged_manuscript(db_session_factory):
    sentence = "SPIRE 1.17.0 may retire a signing algorithm."
    output = {
        "title": "SPIRE 1.17.0 서명 알고리즘 검증 가이드",
        "seo_description": "SPIRE 서명 알고리즘의 전환 조건과 검증 방법을 공식 원문을 기반으로 자세히 설명한다.",
        "category": "보안",
        "tags": ["보안", "SPIRE", "서명", "검증", "알고리즘"],
        "body_markdown": "## 핵심\n\nSPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
        "official_sources": ["https://example.org/official"],
        "fact_claims": [{
            "claim": "SPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
            "claim_translation": sentence,
            "source_sentence": sentence,
            "source_quote": sentence,
        }],
    }
    with db_session_factory() as db:
        source = _source(db, sentence + " " + "Official technical context. " * 20)
        article = Article(
            title=output["title"], body=output["body_markdown"],
            meta_description=output["seo_description"], category=output["category"],
            tags=output["tags"], status=ArticleStatus.REVIEW_PENDING,
            validation_status="NEEDS_REVIEW", publication_status="NOT_PUBLISHED",
        )
        db.add(article)
        db.flush()
        job = GenerationJob(
            status="SUCCEEDED", source_item_id=source.id,
            evidence_snapshot=json.dumps({"official_url": source.url, "page_excerpt": source.summary or sentence + " " + "Official technical context. " * 20}),
            output=json.dumps(output),
        )
        db.add(job)
        db.add(ArticleSource(article_id=article.id, citation=f"SPIRE | {source.url}"))
        db.add(ValidationResult(article_id=article.id, result="NEEDS_REVIEW", details=json.dumps({
            "source_url": source.url,
            "source_excerpt": sentence + " " + "Official technical context. " * 20,
            "fact_claims": output["fact_claims"],
            "generation_job_id": job.id,
            "citation_issues": [],
        }, ensure_ascii=False)))
        db.flush()

        report = revalidate_edited_article(db, article)

        assert report["fact_claim_results"][0]["supported"] is True
        assert article.validation_status == "AUTOMATED_CHECKS_PASSED", report
        db.commit()

        article.body += "\n\n추가된 새 사실 주장이다."
        report = revalidate_edited_article(db, article)
        assert report["fact_claims"] == []
        assert article.validation_status == "NEEDS_REVIEW"
        assert any("달라" in issue for issue in report["fact_issues"])


def test_legacy_v041_claim_json_revalidates_without_exception_and_stays_pending(db_session_factory):
    sentence = "SPIRE 1.17.0 may retire a signing algorithm."
    legacy_claims = [{
        "claim": "SPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
        "source_quote": sentence,
    }]
    output = {
        "title": "SPIRE 1.17.0 서명 알고리즘 검증 가이드",
        "seo_description": "SPIRE 서명 알고리즘의 전환 조건과 검증 방법을 공식 원문 기반으로 설명한다.",
        "category": "보안",
        "tags": ["보안", "SPIRE", "서명", "검증", "알고리즘"],
        "body_markdown": "## 핵심\n\nSPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
        "official_sources": ["https://example.org/official"],
        "fact_claims": legacy_claims,
    }
    excerpt = "Background. " + sentence + " Official technical context. " * 20
    with db_session_factory() as db:
        source = _source(db, excerpt)
        article = Article(
            title=output["title"], body=output["body_markdown"],
            meta_description=output["seo_description"], category=output["category"],
            tags=output["tags"], status=ArticleStatus.REVIEW_PENDING,
            validation_status="NEEDS_REVIEW", publication_status="NOT_PUBLISHED",
        )
        db.add(article)
        db.flush()
        job = GenerationJob(
            status="SUCCEEDED", source_item_id=source.id,
            evidence_snapshot=json.dumps({"official_url": source.url, "page_excerpt": excerpt}),
            output=json.dumps(output),
        )
        db.add(job)
        db.add(ArticleSource(article_id=article.id, citation=f"SPIRE | {source.url}"))
        db.add(ValidationResult(
            article_id=article.id,
            result="NEEDS_REVIEW",
            details=json.dumps({
                "source_url": source.url,
                "source_excerpt": excerpt,
                "fact_claims": legacy_claims,
                "generation_job_id": job.id,
                "citation_issues": [],
            }, ensure_ascii=False),
        ))
        db.flush()

        report = revalidate_edited_article(db, article)

        assert article.validation_status == "NEEDS_REVIEW"
        assert report["fact_claims"] == legacy_claims
        assert report["fact_claim_results"][0]["supported"] is False
        assert "source_language_translation_missing" in report["fact_claim_results"][0]["failure_codes"]
        assert report["revalidation"]["ai_calls"] == 0


def test_revalidation_route_is_idempotent_and_queues_attended_publisher_once(
    client, db_session_factory, monkeypatch,
):
    from app.services.research import auto_approval
    from app.services.scheduler import ensure_scheduler_config

    monkeypatch.setattr(
        auto_approval, "get_settings", lambda: SimpleNamespace(auto_approval_enabled=True)
    )
    sentence = "SPIRE 1.17.0 may retire a signing algorithm."
    title = "SPIRE 1.17.0 서명 알고리즘 검증 가이드"
    body = f"## {title}\n\nSPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다."
    claims = [{
        "claim": "SPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
        "body_sentence": "SPIRE 1.17.0은 서명 알고리즘을 폐기할 수 있다.",
        "claim_translation": sentence,
        "source_sentence": sentence,
        "source_quote": sentence,
    }]
    output = {
        "title": title,
        "seo_description": "SPIRE 서명 알고리즘의 전환 조건과 검증 방법을 공식 원문을 기반으로 자세히 설명한다.",
        "category": "보안",
        "tags": ["보안", "SPIRE", "서명", "검증", "알고리즘"],
        "body_markdown": body,
        "official_sources": ["https://example.org/official"],
        "fact_claims": claims,
    }
    with db_session_factory() as db:
        source = _source(db, sentence + " " + "Official technical context. " * 20)
        article = Article(
            title=title, body=body, meta_description=output["seo_description"],
            category="보안", tags=output["tags"], status=ArticleStatus.REVIEW_PENDING,
            validation_status="NEEDS_REVIEW", publication_status="NOT_PUBLISHED",
            generated_at=datetime.now(UTC),
        )
        db.add(article)
        db.flush()
        job = GenerationJob(
            status="SUCCEEDED", source_item_id=source.id,
            evidence_snapshot=json.dumps({"official_url": source.url, "page_excerpt": sentence + " " + "Official technical context. " * 20}),
            output=json.dumps(output, ensure_ascii=False),
        )
        db.add(job)
        db.add(ArticleSource(article_id=article.id, citation=f"SPIRE | {source.url}"))
        db.add(ValidationResult(
            article_id=article.id,
            result="NEEDS_REVIEW",
            details=json.dumps({
                "source_url": source.url,
                "source_excerpt": sentence + " " + "Official technical context. " * 20,
                "fact_claims": claims,
                "generation_job_id": job.id,
                "citation_issues": [],
                "quality_status": "PASSED",
                "quality_issues": [],
                "fact_issues": [],
            }, ensure_ascii=False),
        ))
        config = ensure_scheduler_config(db)
        config.publisher_auto_queue_enabled = True
        config.automatic_approval_enabled = True
        config.automatic_approval_initialized = True
        db.commit()
        article_id = article.id

    assert "저장된 근거로 재검증" in client.get(f"/articles/{article_id}/edit").text
    response = client.post(f"/articles/{article_id}/revalidate", follow_redirects=False)
    assert response.status_code == 303
    with db_session_factory() as db:
        article = db.get(Article, article_id)
        first_validation_count = len(list(db.scalars(
            select(ValidationResult).where(ValidationResult.article_id == article_id)
        )))
        first_publisher_log_count = len(list(db.scalars(
            select(PublicationLog).where(PublicationLog.article_id == article_id)
        )))
        assert article.status == ArticleStatus.APPROVED
        assert article.fact_checked_at is None
        assert article.publication_status == "PUBLISHING"
        details = json.loads(db.scalar(
            select(ValidationResult).where(ValidationResult.article_id == article_id)
            .order_by(ValidationResult.id.desc()).limit(1)
        ).details)
        assert details["revalidation"]["publisher_queue"]["status"] == "QUEUED_FOR_ATTENDED_EDITOR_INPUT"

    response = client.post(f"/articles/{article_id}/revalidate", follow_redirects=False)
    assert response.status_code == 303
    with db_session_factory() as db:
        article = db.get(Article, article_id)
        assert len(list(db.scalars(
            select(ValidationResult).where(ValidationResult.article_id == article_id)
        ))) == first_validation_count
        assert len(list(db.scalars(
            select(PublicationLog).where(PublicationLog.article_id == article_id)
        ))) == first_publisher_log_count
        assert article.publication_status == "PUBLISHING"
