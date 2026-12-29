import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.api.admin_routes import tistory_worker_claim_next, tistory_worker_queue_status
from app.models.article import Article, ArticleStatus
from app.models.records import (
    ArticleRevision,
    GenerationJob,
    PublicationLog,
    SourceItem,
    ValidationResult,
    WorkerHeartbeat,
)
from app.services.ai.providers import CodexExecutionError, classify_codex_failure
from app.services.auto_queue import process_approved_job_once
from app.services.publishing import PublicationBlocked, PublicationMode, PublicationStatus
from app.services.publishing.mock_publication import record_mock_result
from app.services.research.auto_approval import apply_automatic_approval, has_automatic_approval
from app.services.research.generation import complete_generation_job
from app.services.scheduler import ensure_scheduler_config
from app.services.worker_safety import acknowledge_worker_stop, set_worker_status


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("HTTP 429: too many requests", "usage_limit"),
        ("connection reset by peer", "network"),
        ("temporary failure in name resolution", "network"),
        ("unexpected CLI failure", "unknown"),
    ],
)
def test_codex_failure_classification_is_conservative(message, expected):
    assert classify_codex_failure(message) == expected


def test_usage_limit_persists_through_worker_heartbeat_until_admin_ack(db_session_factory):
    class LimitedProvider:
        status = "codex_cli"

        def generate(self, _prompt):
            raise CodexExecutionError("Codex stopped", failure_kind="usage_limit")

    now = datetime.now(UTC)
    with db_session_factory() as db:
        config = ensure_scheduler_config(db)
        config.queue_worker_enabled = True
        db.add(GenerationJob(
            status="AWAITING_HOST_CLI", source_item_id=1, prompt="fixture",
            approved_for_queue=True, created_at=now,
        ))
        db.add(SourceItem(
            id=1, source_name="GitHub Blog", title="Official source fixture",
            url="https://github.blog/fixture", category="IT", published_at=now,
            collected_at=now,
        ))
        set_worker_status(db, available=True, chatgpt_authenticated=True, now=now)
        result = process_approved_job_once(db, LimitedProvider())
        assert result["status"] == "FAILED_NO_RETRY"
        heartbeat = db.get(WorkerHeartbeat, 1)
        assert heartbeat.queue_state == "LIMIT_REACHED"

        # A fresh worker heartbeat and a process restart cannot clear the persistent stop.
        set_worker_status(db, available=True, chatgpt_authenticated=True, now=now)
        assert db.get(WorkerHeartbeat, 1).queue_state == "LIMIT_REACHED"
        assert process_approved_job_once(db, LimitedProvider())["status"] == "LIMIT_REACHED"
        heartbeat = acknowledge_worker_stop(db, now=now)
        assert heartbeat.queue_state == "IDLE"


def _auto_approval_article(db):
    article = Article(
        title="공식 서버 보안 운영 점검 방법",
        body="공식 서버 보안 운영 점검 방법을 정리한다.\n\n## 점검 순서\n출처에 기록된 서버 설정을 확인한다.",
        category="서버 인프라",
        tags=["서버", "보안", "운영", "점검", "공식 자료"],
        status=ArticleStatus.REVIEW_PENDING,
        validation_status="AUTOMATED_CHECKS_PASSED",
        publication_status="NOT_PUBLISHED",
    )
    db.add(article)
    db.flush()
    excerpt = "공식 서버 보안 운영 점검 방법과 서버 설정을 확인한다. " + ("운영 기준을 설명한다. " * 8)
    details = {
        "source_url": "https://example.com/official",
        "source_excerpt": excerpt,
        "citation_issues": [],
        "quality_status": "PASSED",
        "quality_issues": [],
        "fact_issues": [],
        "fact_claims": [{
            "claim": "서버 설정을 확인한다",
            "source_quote": "공식 서버 보안 운영 점검 방법과 서버 설정을 확인한다.",
        }],
    }
    db.add(ValidationResult(
        article_id=article.id, result="AUTOMATED_CHECKS_PASSED",
        details=json.dumps(details, ensure_ascii=False),
    ))
    return article


def test_automatic_approval_is_opt_in_audited_and_not_a_human_fact_check(db_session_factory, monkeypatch):
    from app.services.research import auto_approval

    monkeypatch.setattr(auto_approval, "get_settings", lambda: SimpleNamespace(auto_approval_enabled=True))
    with db_session_factory() as db:
        article = _auto_approval_article(db)
        db.commit()
        assert apply_automatic_approval(db, article) is True
        assert article.status == ArticleStatus.APPROVED
        assert article.fact_checked_at is None
        assert has_automatic_approval(db, article)
        assert db.scalar(select(ArticleRevision).where(
            ArticleRevision.article_id == article.id,
            ArticleRevision.action == "AUTO_APPROVED_AUTOMATED",
        )) is not None


def test_automatic_approval_blocks_missing_or_mismatched_evidence(db_session_factory, monkeypatch):
    from app.services.research import auto_approval

    monkeypatch.setattr(auto_approval, "get_settings", lambda: SimpleNamespace(auto_approval_enabled=True))
    with db_session_factory() as db:
        article = _auto_approval_article(db)
        validation = db.scalar(select(ValidationResult).where(ValidationResult.article_id == article.id))
        details = json.loads(validation.details)
        details["fact_claims"][0]["source_quote"] = "not present in evidence"
        validation.details = json.dumps(details, ensure_ascii=False)
        db.commit()
        assert apply_automatic_approval(db, article) is False
        assert article.status == ArticleStatus.REVIEW_PENDING
        assert article.fact_checked_at is None
        assert json.loads(validation.details)["automatic_approval"]["status"] == "BLOCKED"


def test_verified_fixture_generation_auto_approves_without_human_factcheck_and_queues_editor(
    db_session_factory, monkeypatch
):
    from app.services.research import auto_approval

    monkeypatch.setattr(auto_approval, "get_settings", lambda: SimpleNamespace(auto_approval_enabled=True))
    with db_session_factory() as db:
        source = SourceItem(
            source_name="GitHub Blog", title="Official server security guidance",
            url="https://github.blog/official/security", category="서버 인프라",
        )
        db.add(source)
        db.flush()
        excerpt = "공식 서버 보안 운영 점검 방법과 서버 설정을 확인한다. " + ("공식 운영 기준을 설명한다. " * 10)
        job = GenerationJob(
            status="HOST_CLI_RUNNING", source_item_id=source.id,
            evidence_snapshot=json.dumps({"official_url": source.url, "page_excerpt": excerpt}),
            prompt="fixture",
        )
        config = ensure_scheduler_config(db)
        config.publisher_auto_queue_enabled = True
        config.automatic_approval_enabled = True
        config.automatic_approval_initialized = True
        db.add(job)
        db.commit()
        output = json.dumps({
            "title": "공식 서버 보안 운영 점검 방법",
            "seo_description": "공식 서버 보안 운영 자료와 설정 점검 방법을 개발자와 운영자 관점에서 자세히 정리하고 검증 기준도 설명한다.",
            "category": "서버 인프라",
            "tags": ["서버", "보안", "운영", "점검", "공식 자료"],
            "body_markdown": (
                "공식 서버 보안 운영 점검 방법을 정리한다.\n\n"
                "## 점검 항목\n\n서버 설정을 확인한다. 운영자는 공식 자료를 대조한다.\n\n"
                    "## 주의 사항\n\n확인되지 않은 사실은 추가하지 않는다. "
                    "변경 전후의 운영 상태와 영향을 공식 문서에서 다시 확인한다."
            ),
            "official_sources": [source.url],
            "fact_claims": [{
                "claim": "서버 설정을 확인한다",
                "source_quote": "공식 서버 보안 운영 점검 방법과 서버 설정을 확인한다.",
            }],
        }, ensure_ascii=False)
        completed, article = complete_generation_job(db, job.id, output)
        assert completed.status == "REVIEW_PENDING", completed.error_message
        validation = db.scalar(select(ValidationResult).where(ValidationResult.article_id == article.id))
        approval_checks = json.loads(validation.details).get("automatic_approval", {}).get("checks")
        assert approval_checks and all(approval_checks.values()), validation.details
        assert article.status == ArticleStatus.APPROVED
        assert article.fact_checked_at is None
        assert article.publication_status == PublicationStatus.PUBLISHING.value
        assert has_automatic_approval(db, article)
        assert tistory_worker_queue_status(db)["pending"] is True
        publisher_claim = tistory_worker_claim_next(db)
        assert publisher_claim["status"] == "PUBLISHING"
        assert publisher_claim["article_id"] == article.id
        details = json.loads(validation.details)
        assert details["automatic_approval"]["status"] == "PASSED"
        assert details["automatic_approval"]["human_fact_check_recorded"] is False
        assert details["publisher_queue"]["status"] == "QUEUED_FOR_ATTENDED_EDITOR_INPUT"


def test_mock_publication_enforces_one_kst_public_result_per_day(db_session_factory, monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    from app.core.config import get_settings

    get_settings.cache_clear()
    now = datetime(2026, 12, 28, 2, 0, tzinfo=UTC)
    with db_session_factory() as db:
        first = Article(
            title="First test article", body="body", status=ArticleStatus.APPROVED,
            fact_checked_at=now, publication_status=PublicationStatus.PUBLISH_PENDING.value,
        )
        second = Article(
            title="Second test article", body="body", status=ArticleStatus.APPROVED,
            fact_checked_at=now, publication_status=PublicationStatus.PUBLISH_PENDING.value,
        )
        db.add_all([first, second])
        db.commit()
        result = record_mock_result(
            db, first, mode=PublicationMode.AUTO_PUBLIC,
            url="http://127.0.0.1/mock-post/first", title=first.title, now=now,
        )
        db.commit()
        assert result == PublicationStatus.SIMULATED_PUBLIC_PUBLISHED
        with pytest.raises(PublicationBlocked, match="한도"):
            record_mock_result(
                db, second, mode=PublicationMode.AUTO_PUBLIC,
                url="http://127.0.0.1/mock-post/second", title=second.title, now=now,
            )
        assert db.scalar(select(PublicationLog.id).where(
            PublicationLog.outcome == PublicationStatus.SIMULATED_PUBLIC_PUBLISHED.value
        )) is not None
