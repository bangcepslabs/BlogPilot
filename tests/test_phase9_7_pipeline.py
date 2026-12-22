import hashlib
import json
import sqlite3
from datetime import UTC, datetime

import httpx
from sqlalchemy import select

from app.models.article import ArticleStatus
from app.models.records import PublicationLog, SourceItem, ValidationResult
from app.services.publishing import (
    ManualPublisher,
    PublicationStatus,
    mark_fact_checked,
    prepare_manual_publication,
    queue_direct_editor_entry,
    record_publication_result,
)
from app.services.publishing.verification import verify_publication
from app.services.research.feeds import FEEDS, collect_feeds
from app.services.research.generation import (
    complete_generation_job,
    request_generation_job,
)
from app.services.research.recommendations import recommendation_data
from scripts.backup_sqlite import backup_database
from scripts.verify_restore import verify


def test_isolated_feed_to_verified_publisher_and_backup_pipeline(db_session_factory, tmp_path):
    now = datetime(2026, 12, 21, 3, tzinfo=UTC)
    def feed_response(request):
        host = request.url.host
        xml = (f"<rss><channel><item><title>{host} Linux server operations health guidance</title>"
               f"<link>https://{host}/fixture-20261221</link><pubDate>Mon, 21 Dec 2026 02:00:00 GMT</pubDate>"
               "<description>Official operations information.</description></item></channel></rss>")
        return httpx.Response(200, request=request, headers={"content-type": "application/rss+xml"}, text=xml)

    with db_session_factory() as db:
        with httpx.Client(transport=httpx.MockTransport(feed_response)) as client:
            assert collect_feeds(db, client=client, now=now)["added"] >= 1
        item = db.scalar(select(SourceItem).where(SourceItem.source_name == FEEDS[0].name))
        assert item and not recommendation_data(db, item, now=now)["duplicate_blocked"]
        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(
            200, request=req, headers={"content-type": "text/html"},
            text=f"<html><title>{item.title}</title><body>Official original technical description.</body></html>"))) as client:
            job = request_generation_job(db, item.id, client=client, now=now)
        job.status = "HOST_CLI_RUNNING"
        db.commit()
        title = "Linux server operations: official health-check guidance"
        seo = "Official Linux server health-check guidance for developers and system operators."
        sentences = ["운영 담당자는 서비스 상태와 공식 원문을 확인한다.",
                     "서버 관리자는 장애 기록을 확인하고 원인을 구분한다.",
                     "개발자는 응답 상태와 로그를 비교해 조치한다.",
                     "관리자는 복구 결과를 다시 확인한다.",
                     "팀은 검증 범위와 남은 위험을 기록한다.",
                     "상태 코드는 웹 요청이 처리된 결과를 나타낸다.",
                     "헬스 엔드포인트는 운영자가 현재 상태를 살피게 한다.",
                     "원문 자료는 주장과 수치의 근거를 제공한다.",
                     "점검 절차는 작은 단계로 나누어 실행한다.",
                     "복구 뒤에는 주요 기능이 동작하는지 검사한다.",
                     "백업 파일은 체크섬과 무결성을 따로 검증한다.",
                     "작업 이력에는 시작 시각과 결과를 함께 남긴다.",
                     "접근 오류는 인증 만료와 네트워크 단절로 나눈다.",
                     "관리자는 불확실 작업을 확인한 뒤 후속 조치한다.",
                     "자동 재실행은 외부 부작용이 없다고 확인될 때만 허용한다."]
        body = "## 핵심 내용\n\n" + "\n\n".join(sentences * 7) + "\n\n| 항목 | 확인 |\n| --- | --- |\n| 원문 | 공식 |\n\n```text\nhealth check\n```\n"
        raw = json.dumps({"title": title, "seo_description": seo, "category": item.category,
                          "tags": ["Linux", "server", "operations", "health", "review"],
                          "body_markdown": body,
                          "official_sources": [item.url]}, ensure_ascii=False)
        completed, article = complete_generation_job(db, job.id, raw)
        assert completed.status == "REVIEW_PENDING" and article is not None
        validation = db.scalar(select(ValidationResult).where(ValidationResult.article_id == article.id))
        assert article.validation_status != "NEEDS_REVIEW", validation.details if validation else "missing validation"
        article.status = ArticleStatus.APPROVED
        db.commit()
        mark_fact_checked(db, article)
        payload = prepare_manual_publication(db, article)
        queue_direct_editor_entry(db, article)
        assert payload.title == title and article.publication_status == PublicationStatus.PUBLISHING.value
        editor_fixture = ManualPublisher().prepare(article, [item.url])
        assert "<h2>" in editor_fixture.body_html and "<table>" in editor_fixture.body_html
        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(
            200, request=req, headers={"content-type": "text/html"}, text=f"<title>{title}</title>"))) as client:
            verified = verify_publication("https://myblog.tistory.com/321", title, client=client)
        record_publication_result(db, article, outcome="PUBLISHED", publication_url=verified.url,
                                  published_title=verified.title, details="mock public confirmation")
        db.commit()
        assert db.scalar(select(PublicationLog).where(PublicationLog.article_id == article.id,
                                                     PublicationLog.outcome == "PUBLISHED"))

    # Verify the online backup and restore primitives against an isolated file DB fixture.
    source = tmp_path / "pipeline.sqlite3"
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE pipeline_result(id INTEGER PRIMARY KEY, status TEXT)")
        db.execute("INSERT INTO pipeline_result(status) VALUES ('PUBLISHED')")
    backup = tmp_path / "pipeline-backup.sqlite3"
    metadata = backup_database(source, backup)
    marker = tmp_path / "pipeline.complete.json"
    marker.write_text(json.dumps({"backup_file": backup.name, "sha256": hashlib.sha256(backup.read_bytes()).hexdigest(),
                                  "record_counts": metadata["record_counts"],
                                  "migration_version": metadata["migration_version"]}), encoding="utf-8")
    restore_dir = tmp_path / "restore"
    restore_dir.mkdir(mode=0o700)
    assert verify(backup, marker, restore_dir)["record_counts_match"]
