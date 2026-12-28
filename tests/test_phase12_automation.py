import json
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest
from sqlalchemy import select

from app.models.article import Article, ArticleStatus
from app.models.records import (
    GenerationJob,
    PublicationLog,
    SourceItem,
    ValidationResult,
)
from app.services.auto_queue import process_approved_job_once
from app.services.operations import operations_snapshot
from app.services.publishing import (
    PublicationBlocked,
    PublicationMode,
    PublicationStatus,
    mark_fact_checked,
    prepare_manual_publication,
)
from app.services.publishing.mock_publication import record_mock_result
from app.services.research.automation import run_generation_once
from app.services.research.feeds import collect_feeds
from app.services.scheduler import ensure_scheduler_config
from app.services.worker_safety import set_worker_status


class Phase12MockProvider:
    status = "mock"

    def __init__(self, source_url: str, category: str):
        self.calls = 0
        self.source_url = source_url
        self.category = category
        self.output = json.dumps({
            "title": "공식 서버 운영 자료를 안전하게 확인하는 실무 방법",
            "seo_description": "공식 서버 운영 문서의 출처와 설명을 비교해 개발자가 따라야 할 안전한 검토 절차를 정리한다.",
            "category": category,
            "tags": ["서버", "운영", "보안", "공식 문서", "개발자"],
            "body_markdown": (
                "## 핵심 내용\n\n"
                "운영자는 공식 자료의 제목과 본문이 같은 변경을 설명하는지 확인한다.\n\n"
                "서버 담당자는 확인한 출처 주소를 작업 기록과 함께 보관한다.\n\n"
                "개발자는 명령을 실행하기 전에 공식 설명의 대상 환경과 조건을 비교한다.\n\n"
                "검토 과정에서 확인하지 못한 수치나 지원 범위는 사실처럼 적지 않는다.\n\n"
                "변경 전에는 영향을 받는 서비스와 복구 절차를 먼저 확인한다.\n\n"
                "운영 로그는 결과를 확인하는 근거로 사용하고 인증값은 기록하지 않는다.\n\n"
                "원문과 일치하지 않는 문장은 자동 검증 단계에서 검토 대상으로 남긴다.\n\n"
                "자동 형식 검사는 전체 문장에 대한 사람의 사실 대조를 대신하지 않는다.\n\n"
                "관리자는 원문과 초안을 확인한 뒤 편집 승인과 사실 대조를 별도로 기록한다.\n\n"
                "### 점검 표\n\n"
                "| 점검 항목 | 확인 내용 |\n| --- | --- |\n| 출처 | 공식 원문 주소 |\n| 주장 | 원문에 근거가 있는 설명 |\n\n"
                "```text\nsource_status = 'verified'\n```\n\n"
                f"공식 출처는 [{self.category}]({self.source_url})에서 확인한다."
            ),
            "official_sources": [self.source_url],
        }, ensure_ascii=False)

    def generate(self, _prompt: str) -> str:
        self.calls += 1
        return self.output


def test_mock_schedule_pipeline_keeps_editorial_and_publication_gates_separate(
    db_session_factory, monkeypatch
):
    monkeypatch.setenv("APP_ENV", "test")
    now = datetime.now(UTC)

    def feed_fixture(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host != "github.blog":
            return httpx.Response(
                200,
                request=request,
                text="<rss><channel></channel></rss>",
                headers={"content-type": "application/rss+xml"},
            )
        xml = (
            "<rss><channel><item>"
            "<title>GitHub official Linux server security operations guidance</title>"
            f"<link>https://{host}/phase12-fixture</link>"
            f"<pubDate>{format_datetime(now - timedelta(hours=1), usegmt=True)}</pubDate>"
            "<description>Official server and developer security guidance.</description>"
            "</item></channel></rss>"
        )
        return httpx.Response(200, request=request, text=xml,
                              headers={"content-type": "application/rss+xml"})

    with db_session_factory() as db:
        config = ensure_scheduler_config(db)
        config.ai_generation_enabled = True
        config.ai_generation_support_confirmed = True
        config.queue_worker_enabled = True
        config.publisher_auto_queue_enabled = False
        config.automation_paused = False
        with httpx.Client(transport=httpx.MockTransport(feed_fixture)) as client:
            collected = collect_feeds(db, client=client, now=now)
        assert collected["added"] == 1

        set_worker_status(db, available=True, chatgpt_authenticated=True, now=now)
        db.commit()

        def create_mock_job(session, source_id, *, now):
            source = session.get(SourceItem, source_id)
            job = GenerationJob(
                status="AWAITING_HOST_CLI",
                source_item_id=source.id,
                prompt="Mock-only phase 12 scheduled content test.",
                evidence_snapshot=json.dumps({
                    "official_url": source.url,
                    "page_excerpt": "Official server and developer security guidance.",
                }),
                created_at=now,
            )
            session.add(job)
            session.flush()
            return job

        scheduled = run_generation_once(
            db,
            slot_key="generation:phase12:2026-12-23:09:00",
            scheduled_for=now,
            now=now,
            request_fn=create_mock_job,
        )
        assert scheduled["status"] == "SUCCEEDED"

        source = db.get(SourceItem, scheduled["source_item_id"])
        provider = Phase12MockProvider(source.url, source.category)
        generated = process_approved_job_once(db, provider)
        assert generated["status"] == "REVIEW_PENDING"
        assert provider.calls == 1

        article = db.get(Article, generated["article_id"])
        validation = db.scalar(
            select(ValidationResult).where(ValidationResult.article_id == article.id)
        )
        assert validation.result == "AUTOMATED_CHECKS_PASSED", validation.details
        assert article.status == ArticleStatus.REVIEW_PENDING
        assert article.fact_checked_at is None
        assert article.publication_status == PublicationStatus.NOT_PUBLISHED.value
        with pytest.raises(PublicationBlocked):
            prepare_manual_publication(db, article)

        article.status = ArticleStatus.APPROVED
        db.flush()
        with pytest.raises(PublicationBlocked):
            prepare_manual_publication(db, article)

        mark_fact_checked(db, article)
        prepare_manual_publication(db, article)
        simulated = record_mock_result(
            db,
            article,
            mode=PublicationMode.AUTO_PUBLIC,
            url=f"http://127.0.0.1/mock-post/{article.id}",
            title=article.title,
        )
        db.commit()

        assert simulated == PublicationStatus.SIMULATED_PUBLIC_PUBLISHED
        assert article.publication_status == PublicationStatus.SIMULATED_PUBLIC_PUBLISHED.value
        assert config.publisher_auto_queue_enabled is False
        assert db.scalar(select(PublicationLog).where(
            PublicationLog.article_id == article.id,
            PublicationLog.outcome == PublicationStatus.PUBLISHED.value,
        )) is None


def test_scheduler_state_distinguishes_daemon_from_active_schedule(db_session_factory):
    with db_session_factory() as db:
        config = ensure_scheduler_config(db)
        config.collection_enabled = True
        config.ai_generation_enabled = True
        config.ai_generation_support_confirmed = True

        stopped = operations_snapshot(db, scheduler_running=False)
        assert stopped["scheduler_state"] == "STOPPED"
        assert stopped["collection_schedule_state"] == "CONFIGURED_SCHEDULER_STOPPED"
        assert stopped["generation_schedule_state"] == "CONFIGURED_SCHEDULER_STOPPED"
        assert stopped["next_collection_at"] is None
        assert stopped["next_generation_at"] is None

        running = operations_snapshot(db, scheduler_running=True)
        assert running["scheduler_state"] == "RUNNING"
        assert running["collection_schedule_state"] == "SCHEDULED"
        assert running["generation_schedule_state"] == "SCHEDULED"
        assert running["next_collection_at"] is not None
        assert running["next_generation_at"] is not None
