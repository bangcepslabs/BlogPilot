from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select

from app.models.article import Article, ArticleStatus
from app.models.records import ArticleSource, LegacyPost, PublicationLog, ScheduledRun
from app.services.publishing import (
    ManualPublisher,
    MockPublisher,
    PublicationBlocked,
    PublicationStatus,
    prepare_manual_publication,
)
from app.services.publishing.verification import (
    VerifiedPublication,
    find_publication_by_title,
    verify_publication,
)


@pytest.fixture(autouse=True)
def mock_publication_verifier(monkeypatch):
    monkeypatch.setattr(
        "app.api.admin_routes.verify_publication",
        lambda url, title: VerifiedPublication(url=url, title=title),
    )


def _article(db, *, status=ArticleStatus.APPROVED, fact_checked=False, body=None):
    article = Article(
        title="안전한 티스토리 발행",
        body=body or "## 서식 유지\n\n**굵게**와 [공식 링크](https://example.com/docs)\n\n| 항목 | 값 |\n| --- | --- |\n| 표 | 유지 |\n\n```python\nprint('safe')\n```\n\n<script>alert(1)</script>",
        meta_description="검토된 게시글 설명",
        category="개발",
        tags=["티스토리", "보안", "블로그", "Markdown", "HTML"],
        status=status,
        validation_status="AUTOMATED_CHECKS_PASSED",
        fact_checked_at=datetime.now(UTC) if fact_checked else None,
    )
    db.add(article)
    db.flush()
    db.add(ArticleSource(article_id=article.id, citation="공식 문서 | https://example.com/docs"))
    db.flush()
    return article


def test_mock_publisher_renders_safe_formatted_html(db_session_factory):
    with db_session_factory() as db:
        article = _article(db, fact_checked=True)
        prepared = prepare_manual_publication(db, article, publisher=MockPublisher())

        assert prepared.status == PublicationStatus.PUBLISH_PENDING
        assert "<h2>서식 유지</h2>" in prepared.body_html
        assert "<strong>굵게</strong>" in prepared.body_html
        assert "<table>" in prepared.body_html
        assert "<thead>" not in prepared.body_html
        assert "<th>" not in prepared.body_html
        assert "<td><strong>항목</strong></td>" in prepared.body_html
        assert "<td><strong>값</strong></td>" in prepared.body_html
        assert "<pre><code>" in prepared.body_html
        assert '<a href="https://example.com/docs"' in prepared.body_html
        assert "<script>" not in prepared.body_html
        assert "&lt;script&gt;" in prepared.body_html
        bad_source = ManualPublisher().prepare(article, ["잘못된 링크 | https://["])
        assert "잘못된 링크</li>" in bad_source.body_html
        assert 'href="https://["' not in bad_source.body_html
        assert article.publication_status == PublicationStatus.PUBLISH_PENDING.value


def test_publisher_deduplicates_official_citations_against_body_and_each_other(db_session_factory):
    from app.services.publishing import _body_with_citations

    with db_session_factory() as db:
        article = _article(
            db,
            body="본문의 [공식 문서](https://example.com/docs?utm_source=article)를 확인한다.",
        )
        rendered = _body_with_citations(
            article,
            [
                "공식 문서 | https://example.com/docs",
                "중복 링크 | https://EXAMPLE.com/docs/?utm_campaign=source",
                "별도 문서 | https://example.com/other",
            ],
        )

    assert rendered.count('href="https://example.com/docs?utm_source=article"') == 1
    assert rendered.count('href="https://example.com/other"') == 1
    assert "<h2>공식 출처</h2>" in rendered


def test_manual_publisher_requires_approval_and_explicit_fact_check(db_session_factory):
    with db_session_factory() as db:
        draft = _article(db, status=ArticleStatus.REVIEW_PENDING, fact_checked=True)
        unchecked = _article(db, fact_checked=False)

        for article in (draft, unchecked):
            with pytest.raises(PublicationBlocked):
                prepare_manual_publication(db, article)
            assert article.publication_status == PublicationStatus.NOT_PUBLISHED.value


def test_preparation_blocks_duplicate_and_uncertain_publication(db_session_factory):
    with db_session_factory() as db:
        article = _article(db, fact_checked=True)
        prepare_manual_publication(db, article)
        with pytest.raises(PublicationBlocked):
            prepare_manual_publication(db, article)

        article.publication_status = PublicationStatus.PUBLISH_UNCERTAIN.value
        with pytest.raises(PublicationBlocked):
            prepare_manual_publication(db, article, retry_failed=True)


def test_failed_publication_requires_explicit_retry_confirmation(db_session_factory):
    with db_session_factory() as db:
        article = _article(db, fact_checked=True)
        article.publication_status = PublicationStatus.PUBLISH_FAILED.value
        with pytest.raises(PublicationBlocked):
            prepare_manual_publication(db, article)

        prepared = prepare_manual_publication(db, article, retry_failed=True)
        assert prepared.status == PublicationStatus.PUBLISH_PENDING


def test_prepare_route_requires_fact_check_and_exposes_manual_editor(client, db_session_factory):
    with db_session_factory() as db:
        article = _article(db, fact_checked=False)
        article_id = article.id
        db.commit()

    blocked = client.post(f"/articles/{article_id}/tistory/prepare", data={"_csrf": "test-csrf"})
    assert blocked.status_code == 409

    checked = client.post(
        f"/articles/{article_id}/fact-check",
        data={"_csrf": "test-csrf", "confirmed": "true"},
    )
    assert checked.status_code == 200
    prepared = client.post(
        f"/articles/{article_id}/tistory/prepare", data={"_csrf": "test-csrf"}
    )
    assert prepared.status_code == 200
    assert prepared.url.path == f"/articles/{article_id}/tistory"

    page = client.get(f"/articles/{article_id}/tistory")
    assert page.status_code == 200
    assert "티스토리 공식 페이지 열기" in page.text
    assert "티스토리 본문 복사" in page.text
    assert "PUBLISH_PENDING" not in page.text
    assert "data:image" not in page.text

    with db_session_factory() as db:
        article = db.get(Article, article_id)
        assert article is not None and article.fact_checked_at is not None
        assert article.publication_status == PublicationStatus.PUBLISH_PENDING.value
        log = db.scalar(select(PublicationLog).where(PublicationLog.article_id == article_id))
        assert log is not None and log.outcome == PublicationStatus.PUBLISH_PENDING.value


def test_fact_check_requires_approved_article_and_source(client, db_session_factory):
    with db_session_factory() as db:
        article = _article(db, status=ArticleStatus.DRAFT)
        article_id = article.id
        db.commit()
    response = client.post(
        f"/articles/{article_id}/fact-check",
        data={"_csrf": "test-csrf", "confirmed": "true"},
    )
    assert response.status_code == 409


def test_published_state_requires_url_and_is_persisted(client, db_session_factory):
    with db_session_factory() as db:
        article = _article(db, fact_checked=True)
        article.publication_status = PublicationStatus.PUBLISH_PENDING.value
        article_id = article.id
        db.commit()

    missing_url = client.post(
        f"/articles/{article_id}/tistory/result",
        data={"_csrf": "test-csrf", "outcome": "PUBLISHED", "details": "공개 확인"},
    )
    assert missing_url.status_code == 422
    saved = client.post(
        f"/articles/{article_id}/tistory/result",
        data={
            "_csrf": "test-csrf",
            "outcome": "PUBLISHED",
            "publication_url": "https://myblog.tistory.com/123",
            "details": "공개 화면에서 확인했다.",
        },
    )
    assert saved.status_code == 200

    duplicate = client.post(
        f"/articles/{article_id}/tistory/prepare", data={"_csrf": "test-csrf"}
    )
    assert duplicate.status_code == 409
    with db_session_factory() as db:
        article = db.get(Article, article_id)
        assert article is not None
        assert article.publication_status == PublicationStatus.PUBLISHED.value
        assert article.publication_url == "https://myblog.tistory.com/123"
        assert article.published_title == article.title
        assert article.publication_confirmed_at is not None
        events = list(db.scalars(select(PublicationLog).where(PublicationLog.article_id == article_id)))
        assert [event.outcome for event in events] == ["PUBLISHED"]
        assert events[0].created_at is not None


def test_uncertain_result_blocks_republication_until_resolved(client, db_session_factory):
    with db_session_factory() as db:
        article = _article(db, fact_checked=True)
        article.publication_status = PublicationStatus.PUBLISH_PENDING.value
        article_id = article.id
        db.commit()

    uncertain = client.post(
        f"/articles/{article_id}/tistory/result",
        data={"_csrf": "test-csrf", "outcome": "PUBLISH_UNCERTAIN", "details": "발행 결과 확인이 필요하다."},
    )
    assert uncertain.status_code == 200
    duplicate = client.post(
        f"/articles/{article_id}/tistory/prepare", data={"_csrf": "test-csrf"}
    )
    assert duplicate.status_code == 409
    trash = client.post(
        f"/articles/{article_id}/delete", data={"_csrf": "test-csrf"}
    )
    assert trash.status_code == 409


def test_uncertain_private_publication_can_be_confirmed_without_republishing(
    client, db_session_factory
):
    import json

    with db_session_factory() as db:
        article = _article(db, fact_checked=True)
        article.publication_status = PublicationStatus.PUBLISH_UNCERTAIN.value
        article_id = article.id
        db.add(PublicationLog(
            article_id=article_id, outcome="PUBLISHING", details="WORKER_REPORTED:PUBLISH_UNCERTAIN"
        ))
        db.add(PublicationLog(
            article_id=article_id, outcome="PUBLISH_UNCERTAIN", details="final confirmation missing"
        ))
        run = ScheduledRun(
            idempotency_key="publication:uncertain-private-resolution",
            task_kind="publication",
            scheduled_for=datetime.now(UTC),
            status="PUBLISH_UNCERTAIN",
            result_summary=json.dumps({"article_id": article_id, "mode": "AUTO_PRIVATE"}),
            error_message="final confirmation missing",
        )
        db.add(run)
        db.commit()
        run_id = run.id

    response = client.post(
        f"/articles/{article_id}/tistory/result",
        data={
            "_csrf": "test-csrf",
            "outcome": "PRIVATE_REGISTERED",
            "publication_url": "https://myblog.tistory.com/57",
            "details": "관리 글 목록에서 제목과 비공개 상태를 확인했다.",
        },
    )
    assert response.status_code == 200
    duplicate = client.post(
        f"/articles/{article_id}/tistory/prepare", data={"_csrf": "test-csrf"}
    )
    assert duplicate.status_code == 409

    with db_session_factory() as db:
        article = db.get(Article, article_id)
        assert article.publication_status == PublicationStatus.PRIVATE_REGISTERED.value
        assert article.publication_url == "https://myblog.tistory.com/57"
        assert article.published_title == article.title
        assert article.publication_confirmed_at is not None
        logs = list(db.scalars(
            select(PublicationLog).where(PublicationLog.article_id == article_id)
        ))
        assert any(row.outcome == "PUBLISH_UNCERTAIN" for row in logs)
        confirmed_log = next(row for row in logs if row.outcome == "PRIVATE_REGISTERED")
        assert "TISTORY_POST_ID:57" in confirmed_log.details
        run = db.get(ScheduledRun, run_id)
        assert run.status == "SUCCEEDED"
        assert run.error_message == ""
        summary = json.loads(run.result_summary)
        assert summary["confirmed_outcome"] == "PRIVATE_REGISTERED"
        assert summary["publication_url"] == article.publication_url


def test_uncertain_resolution_rejects_visibility_mismatch_with_claimed_mode(
    client, db_session_factory
):
    with db_session_factory() as db:
        article = _article(db, fact_checked=True)
        article.publication_status = PublicationStatus.PUBLISH_UNCERTAIN.value
        article_id = article.id
        db.add(PublicationLog(
            article_id=article_id, outcome="PUBLISHING", details="AUTO_PUBLICATION_SUBMIT_INTENT:AUTO_PRIVATE"
        ))
        db.commit()

    response = client.post(
        f"/articles/{article_id}/tistory/result",
        data={
            "_csrf": "test-csrf",
            "outcome": "PUBLISHED",
            "publication_url": "https://myblog.tistory.com/fastapi-official-features",
        },
    )
    assert response.status_code == 422
    with db_session_factory() as db:
        assert db.get(Article, article_id).publication_status == PublicationStatus.PUBLISH_UNCERTAIN.value


def test_editing_prepared_article_invalidates_fact_check_and_marks_uncertain(client, db_session_factory):
    with db_session_factory() as db:
        article = _article(db, fact_checked=True)
        article.publication_status = PublicationStatus.PUBLISH_PENDING.value
        article_id = article.id
        db.commit()

    response = client.post(
        f"/articles/{article_id}/edit",
        data={
            "_csrf": "test-csrf",
            "title": "수정 제목",
            "body": "수정 본문",
            "meta_description": "수정 설명으로 테스트할 만큼 충분히 긴 SEO 메타 설명 내용이다. 이 문장은 최소 길이를 만족한다.",
            "category": "개발",
            "tags": "태그1, 태그2, 태그3, 태그4, 태그5",
            "sources": "공식 문서 | https://example.com/docs",
        },
    )
    assert response.status_code == 200
    with db_session_factory() as db:
        article = db.get(Article, article_id)
        assert article is not None
        assert article.fact_checked_at is None
        assert article.publication_status == PublicationStatus.PUBLISH_UNCERTAIN.value


def test_result_url_rejects_non_http_and_credentials(client, db_session_factory):
    with db_session_factory() as db:
        article = _article(db, fact_checked=True)
        article.publication_status = PublicationStatus.PUBLISH_PENDING.value
        article_id = article.id
        db.commit()
    for url in ("javascript:alert(1)", "https://user:pass@example.com/post", "https://["):
        response = client.post(
            f"/articles/{article_id}/tistory/result",
            data={"_csrf": "test-csrf", "outcome": "PUBLISHED", "publication_url": url},
        )
        assert response.status_code == 422


def test_result_url_normalization_blocks_duplicate_published_link(client, db_session_factory):
    with db_session_factory() as db:
        article = _article(db, fact_checked=True)
        article.publication_status = PublicationStatus.PUBLISH_PENDING.value
        article_id = article.id
        existing = _article(db, fact_checked=True, body="다른 게시글 본문이다.")
        existing.publication_status = PublicationStatus.PUBLISHED.value
        existing.publication_url = "https://myblog.tistory.com/123"
        db.commit()
    response = client.post(
        f"/articles/{article_id}/tistory/result",
        data={
            "_csrf": "test-csrf",
            "outcome": "PUBLISHED",
            "publication_url": "https://MYBLOG.tistory.com/123/?utm_source=admin",
        },
    )
    assert response.status_code == 422


def test_existing_legacy_post_url_cannot_be_recorded_as_new_publish(client, db_session_factory):
    with db_session_factory() as db:
        article = _article(db, fact_checked=True)
        article.publication_status = PublicationStatus.PUBLISH_PENDING.value
        article_id = article.id
        db.add(LegacyPost(
            title="기존 글",
            url="https://oldblog.tistory.com/456",
            normalized_title="기존글",
            normalized_url="https://oldblog.tistory.com/456",
        ))
        db.commit()
    response = client.post(
        f"/articles/{article_id}/tistory/result",
        data={
            "_csrf": "test-csrf",
            "outcome": "PUBLISHED",
            "publication_url": "https://oldblog.tistory.com/456?utm_campaign=check",
        },
    )
    assert response.status_code == 422


def test_public_page_verification_checks_title_redirect_and_rejects_ssrf():
    transport = httpx.MockTransport(lambda request: httpx.Response(
        200, request=request, headers={"content-type": "text/html"},
        text="<html><title>Verified article</title></html>",
    ))
    with httpx.Client(transport=transport) as client:
        result = verify_publication("https://myblog.tistory.com/123", "Verified article", client=client)
        assert result.title == "Verified article"
        with pytest.raises(ValueError, match="티스토리"):
            verify_publication("https://127.0.0.1/admin", "Verified article", client=client)


def test_public_page_verification_rejects_login_and_title_mismatch():
    with (
        httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(
            200, request=request, headers={"content-type": "text/html"},
            text="<html><title>Login</title></html>",
        ))) as client,
        pytest.raises(ValueError),
    ):
        verify_publication("https://myblog.tistory.com/123", "Verified article", client=client)


def test_public_index_fallback_finds_and_verifies_exact_title_link():
    def respond(request):
        if request.url.path == "/":
            return httpx.Response(
                200, request=request, headers={"content-type": "text/html"},
                text=(
                    '<a href="/50">Verified article. A harmless test post excerpt.</a>'
                ),
            )
        if request.url.path == "/50":
            return httpx.Response(
                200, request=request, headers={"content-type": "text/html"},
                text="<html><title>Verified article</title></html>",
            )
        return httpx.Response(404, request=request)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        result = find_publication_by_title(
            "https://myblog.tistory.com/manage/newpost",
            "Verified article",
            client=client,
        )

    assert result == VerifiedPublication("https://myblog.tistory.com/50", "Verified article")


def test_public_index_fallback_rejects_ambiguous_title_matches():
    def respond(request):
        return httpx.Response(
            200, request=request, headers={"content-type": "text/html"},
            text=(
                '<a href="/50">Verified article</a>'
                '<a href="/51">Verified article</a>'
            ),
        )

    with (
        httpx.Client(transport=httpx.MockTransport(respond)) as client,
        pytest.raises(ValueError, match="exactly one"),
    ):
        find_publication_by_title(
            "https://myblog.tistory.com/manage/newpost",
            "Verified article",
            client=client,
        )


def test_existing_tistory_title_is_warned_without_automatic_removal(client, db_session_factory):
    with db_session_factory() as db:
        article = _article(db, fact_checked=True, body="같은 제목의 검토 원고다.")
        article_id = article.id
        db.add(LegacyPost(
            title=article.title,
            url="https://oldblog.tistory.com/22",
            normalized_title="안전한티스토리발행",
            normalized_url="https://oldblog.tistory.com/22",
        ))
        db.commit()

    response = client.post(
        f"/articles/{article_id}/tistory/prepare", data={"_csrf": "test-csrf"}
    )
    assert response.status_code == 200
    assert "같은 제목의 게시글이 있다" in response.text
    assert "https://oldblog.tistory.com/22" in response.text
    assert "중복 가능성" not in response.text or "게시글 목록" in response.text
