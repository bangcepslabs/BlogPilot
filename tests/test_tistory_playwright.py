from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import create_app
from app.models.article import Article, ArticleStatus
from app.models.records import ArticleSource, PublicationLog
from app.services.publishing import (
    PublicationBlocked,
    PublicationStatus,
    queue_direct_editor_entry,
)
from scripts.tistory_playwright import (
    _normalized_plain_text,
    configured_editor_url,
    editor_diagnostics,
    is_login_or_challenge,
    missing_editor_formatting,
)


def _article(db, *, approved=True, fact_checked=True):
    article = Article(
        title="Playwright 에디터 입력 검증",
        body="## 제목\n\n본문이다.",
        category="개발",
        tags=["Playwright", "티스토리"],
        status=ArticleStatus.APPROVED if approved else ArticleStatus.REVIEW_PENDING,
        fact_checked_at=datetime.now(UTC) if fact_checked else None,
        publication_status=PublicationStatus.PUBLISH_PENDING.value,
    )
    db.add(article)
    db.flush()
    db.add(ArticleSource(article_id=article.id, citation="공식 문서 | https://example.com/docs"))
    db.flush()
    return article


def test_editor_queue_requires_approved_and_fact_checked(db_session_factory):
    with db_session_factory() as db:
        for approved, checked in ((False, True), (True, False)):
            article = _article(db, approved=approved, fact_checked=checked)
            try:
                queue_direct_editor_entry(db, article)
            except PublicationBlocked:
                pass
            else:
                raise AssertionError("unapproved or unchecked article entered the queue")
            assert article.publication_status == PublicationStatus.PUBLISH_PENDING.value


def test_editor_queue_claim_and_completion_are_single_use(client, db_session_factory):
    assert client.get("/api/v1/worker/tistory/queue").json() == {"pending": False}
    with db_session_factory() as db:
        article = _article(db)
        article_id = article.id
        db.commit()

    queued = client.post(
        f"/articles/{article_id}/tistory/direct", data={"_csrf": "test-csrf"}
    )
    assert queued.status_code == 200
    assert "Playwright 직접 작성 요청" not in queued.text
    assert client.get("/api/v1/worker/tistory/queue").json() == {"pending": True}

    claim = client.post("/api/v1/worker/tistory/claim-next", json={})
    assert claim.status_code == 200
    payload = claim.json()
    assert payload["article_id"] == article_id
    assert "<h2>제목</h2>" in payload["body_html"]
    assert payload["category"] == "개발"
    assert payload["tags"] == ["Playwright", "티스토리"]

    duplicate_claim = client.post("/api/v1/worker/tistory/claim-next", json={})
    assert duplicate_claim.json() == {"status": "idle"}
    assert client.get("/api/v1/worker/tistory/queue").json() == {"pending": False}

    completed = client.post(
        f"/api/v1/worker/tistory/{article_id}/complete",
        json={"outcome": "EDITOR_READY"},
    )
    assert completed.json()["status"] == PublicationStatus.PUBLISH_PENDING.value
    with db_session_factory() as db:
        article = db.get(Article, article_id)
        assert article is not None
        assert article.publication_status == PublicationStatus.PUBLISH_PENDING.value
        history = list(db.scalars(
            select(PublicationLog)
            .where(PublicationLog.article_id == article_id)
            .order_by(PublicationLog.id)
        ))
        assert [event.outcome for event in history] == [
            PublicationStatus.PUBLISHING.value,
            PublicationStatus.PUBLISH_PENDING.value,
        ]
        assert "no save or publish" in history[-1].details.lower()


def test_uncertain_editor_worker_result_blocks_requeue(client, db_session_factory):
    with db_session_factory() as db:
        article = _article(db)
        article_id = article.id
        db.commit()
    client.post(f"/articles/{article_id}/tistory/direct", data={"_csrf": "test-csrf"})
    client.post("/api/v1/worker/tistory/claim-next", json={})
    response = client.post(
        f"/api/v1/worker/tistory/{article_id}/complete",
        json={"outcome": "PUBLISH_UNCERTAIN", "details": "editor state must be checked"},
    )
    assert response.json()["status"] == PublicationStatus.PUBLISH_UNCERTAIN.value
    assert client.post(
        f"/articles/{article_id}/tistory/direct", data={"_csrf": "test-csrf"}
    ).status_code == 409


def test_tistory_worker_api_requires_worker_token():
    response = TestClient(create_app()).post("/api/v1/worker/tistory/claim-next", json={})
    assert response.status_code == 401


def test_publisher_heartbeat_and_admin_status_only_expose_safe_fields(client):
    result = client.post(
        "/api/v1/worker/tistory/heartbeat", json={"state": "READY", "headless": True}
    )
    assert result.status_code == 200
    status = client.get("/api/v1/admin/tistory/status")
    assert status.status_code == 200
    assert status.json()["worker_state"] == "READY"
    assert status.json()["headless"] is True
    assert status.json()["automatic_publication"] is False
    assert "cookie" not in status.text.lower()
    assert "token" not in status.text.lower()


def test_login_and_security_challenges_are_detected_without_attempting_bypass():
    class Body:
        def inner_text(self, **kwargs):
            return "보안 확인을 완료해 주세요"

    class Page:
        url = "https://www.tistory.com/login"

        def locator(self, _selector):
            return Body()

    assert is_login_or_challenge(Page()) is True

    class NormalEditorCopy:
        url = "https://bangceps.tistory.com/manage/newpost"

        def locator(self, _selector):
            class Text:
                def inner_text(self, **kwargs):
                    return "글 설정에서 로그인을 안내하는 도움말을 확인한다."

            return Text()

    assert is_login_or_challenge(NormalEditorCopy()) is False


def test_editor_url_must_be_blog_specific_and_safe():
    assert configured_editor_url(
        "https://bangceps.tistory.com/manage/newpost/?type=post&returnURL=%2Fmanage%2Fposts%2F"
    ).startswith("https://bangceps.tistory.com/manage/newpost")

    generic = "https://www.tistory.com/manage/newpost"
    try:
        configured_editor_url(generic)
    except RuntimeError:
        pass
    else:
        raise AssertionError("generic Tistory URL must not be accepted")

    external_return = (
        "https://bangceps.tistory.com/manage/newpost?returnURL=https://evil.example"
    )
    try:
        configured_editor_url(external_return)
    except RuntimeError:
        pass
    else:
        raise AssertionError("external return URLs must not be accepted")


def test_editor_diagnostics_exclude_query_and_control_values():
    class Locator:
        first = None

        def __init__(self):
            self.first = self

        def is_visible(self, **kwargs):
            return False

        def evaluate_all(self, script):
            assert "el.value" not in script
            return [{"tag": "input", "name": "title", "placeholder": "제목"}]

    class Frame:
        name = "editor"
        url = "https://bangceps.tistory.com/manage/newpost?session=do-not-log"

        def locator(self, _selector):
            return Locator()

    class Page:
        def __init__(self):
            self.url = "https://bangceps.tistory.com/manage/newpost?token=do-not-log"
            self.frames = [Frame()]

        def locator(self, _selector):
            return Locator()

    result = editor_diagnostics(Page())
    assert result["location"] == "bangceps.tistory.com/manage/newpost"
    assert result["frames"][0]["location"] == "bangceps.tistory.com/manage/newpost"
    assert "do-not-log" not in str(result)
    assert "must-not-appear" not in str(result)


def test_editor_format_check_accepts_equivalent_rich_text_markup():
    expected = (
        '<h2>Heading</h2><strong>Bold</strong><pre><code>print("ok")</code></pre>'
        '<table><tr><td>Cell</td></tr></table><a href="https://example.com">Link</a>'
    )
    rendered = (
        '<h3>Heading</h3><b>Bold</b><pre class="tt-code">print("ok")</pre>'
        '<table><tr><td>Cell</td></tr></table><a href="https://example.com">Link</a>'
    )

    assert missing_editor_formatting(expected, rendered) == []
    assert missing_editor_formatting(expected, "<p>plain text</p>") == [
        "heading",
        "table",
        "code block",
        "bold text",
        "link",
    ]


def test_editor_text_check_normalizes_html_entities_unicode_and_whitespace():
    assert _normalized_plain_text("<p>안녕&nbsp; 세계</p>") == "안녕 세계"
    assert _normalized_plain_text("Cafe\u0301\n  API") == "Café API"


def test_stale_login_path_with_visible_editor_title_is_not_treated_as_login():
    class Locator:
        def __init__(self, selector):
            self.first = self
            self.selector = selector

        def is_visible(self, **kwargs):
            return "placeholder" in self.selector and "제목" in self.selector

        def inner_text(self, **kwargs):
            return ""

    class Page:
        url = "https://bangceps.tistory.com/auth/login"

        def locator(self, selector):
            return Locator(selector)

    assert is_login_or_challenge(Page()) is False
