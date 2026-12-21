from __future__ import annotations

import secrets
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.main import create_app
from app.models.article import Article, ArticleStatus
from app.models.records import ArticleRevision, ArticleSource
from app.security import clear_login_failures, hash_password, verify_password


def test_unauthenticated_admin_routes_are_blocked(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", hash_password("strong local password 123"))
    monkeypatch.setenv("APP_SESSION_SECRET", "s" * 48)
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as client:
            assert client.get("/articles", follow_redirects=False).status_code == 303
            assert client.get("/api/v1/admin/articles").status_code == 401
            assert client.get("/articles/1/tistory", follow_redirects=False).status_code == 303
            assert client.post("/articles/1/tistory/prepare", follow_redirects=False).status_code == 303
            health = client.get("/health")
            assert health.json() == {"status": "ok"}
            assert "set-cookie" not in health.headers
    finally:
        get_settings.cache_clear()


def test_login_csrf_and_logout(monkeypatch, client):
    password = "strong local password 123"
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", hash_password(password))
    monkeypatch.setenv("APP_SESSION_SECRET", "k" * 48)
    client.app.state.test_auth_bypass = False
    get_settings.cache_clear()
    try:
        page = client.get("/login")
        csrf = page.text.split('name="_csrf" value="')[1].split('"')[0]
        assert client.post("/login", data={"_csrf": csrf, "password": password}, follow_redirects=False).status_code == 303
        assert client.get("/articles").status_code == 200
        assert client.post("/articles/1/tistory/prepare", follow_redirects=False).status_code == 403
        assert client.post("/logout", data={"_csrf": csrf}, follow_redirects=False).status_code == 303
        assert client.get("/articles", follow_redirects=False).status_code == 303
    finally:
        get_settings.cache_clear()


def test_login_failure_rate_limit(monkeypatch, client):
    clear_login_failures("testclient")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", hash_password("strong local password 123"))
    monkeypatch.setenv("APP_SESSION_SECRET", "z" * 48)
    client.app.state.test_auth_bypass = False
    get_settings.cache_clear()
    try:
        page = client.get("/login")
        csrf = page.text.split('name="_csrf" value="')[1].split('"')[0]
        for _ in range(5):
            assert client.post("/login", data={"_csrf": csrf, "password": "wrong"}, follow_redirects=False).status_code == 303
        assert client.post("/login", data={"_csrf": csrf, "password": "wrong"}, follow_redirects=False).status_code == 429
    finally:
        get_settings.cache_clear()


def test_article_admin_save_approval_trash_restore_and_export(client, db_session_factory):
    with db_session_factory() as db:
        article = Article(title="Original title", body="# Safe\n\n<script>alert(1)</script>",
                          meta_description="Original description", category="Dev", tags=["one"])
        db.add(article)
        db.commit()
        article_id = article.id

    edit = client.get(f"/articles/{article_id}/edit")
    assert edit.status_code == 200
    assert "&lt;script&gt;" in edit.text
    saved = client.post(f"/articles/{article_id}/edit", data={
        "_csrf": "test-csrf", "title": "Edited title", "body": "# Heading\n\nBody",
        "meta_description": "SEO description for the approved local test article", "category": "Security",
        "tags": "python, security, linux, backend, safe", "sources": "Official | https://example.com/source",
    }, follow_redirects=False)
    assert saved.status_code == 303
    with db_session_factory() as db:
        article = db.get(Article, article_id)
        assert article.title == "Edited title" and article.body == "# Heading\n\nBody"
        assert len(list(db.scalars(select(ArticleRevision).where(ArticleRevision.article_id == article_id)))) == 1
        assert list(db.scalars(select(ArticleSource).where(ArticleSource.article_id == article_id)))

    assert client.post(f"/articles/{article_id}/approve", data={"_csrf": "test-csrf"}, follow_redirects=False).status_code == 303
    assert client.post(f"/articles/{article_id}/edit", data={
        "_csrf": "test-csrf", "title": "Edited again", "body": "body", "meta_description": "A sufficiently descriptive SEO summary for this test article.",
        "category": "Security", "tags": "python, security, linux, backend, safe", "sources": "",
    }, follow_redirects=False).status_code == 303
    with db_session_factory() as db:
        article = db.get(Article, article_id)
        assert article.status == ArticleStatus.REVIEW_PENDING
        assert article.approved_at is None

    html_export = client.get(f"/articles/{article_id}/export.html")
    assert html_export.status_code == 200 and "Edited again" in html_export.text
    assert "<script>" not in html_export.text
    assert client.get(f"/articles/{article_id}/export.md").text == "body"
    assert client.post(f"/articles/{article_id}/delete", data={"_csrf": "test-csrf"}, follow_redirects=False).status_code == 303
    assert client.get(f"/articles/{article_id}/edit").status_code == 404
    assert client.post(f"/articles/{article_id}/restore", data={"_csrf": "test-csrf"}, follow_redirects=False).status_code == 303
    assert client.get(f"/articles/{article_id}/edit").status_code == 200


def test_unsaved_markdown_preview_and_html_export_are_sanitized_and_unstored(client, db_session_factory):
    with db_session_factory() as db:
        article = Article(title="Stored title", body="Stored body", meta_description="Stored description")
        db.add(article)
        db.commit()
        article_id = article.id

    current_body = (
        "## 최신 편집 소제목\n\n새 문단을 검토한다.\n\n"
        "| 이름 | 값 |\n| --- | --- |\n| CPU | 2 |\n\n"
        "```python\nprint('<script>')\n```\n\n"
        "[공식 링크](https://example.com/guide) [위험](javascript:alert(1))\n\n"
        "<script>alert('xss')</script>"
    )
    payload = {
        "title": "Unsaved <script>Title</script>",
        "body_markdown": current_body,
        "seo_description": "Unsaved SEO description used for the editor export test.",
        "official_sources": ["Guide | https://example.com/official"],
    }
    preview = client.post(f"/api/v1/admin/articles/{article_id}/preview", json=payload)
    assert preview.status_code == 200
    rendered = preview.json()["html"]
    assert "<h2>최신 편집 소제목</h2>" in rendered
    assert "새 문단을 검토한다." in rendered
    assert "<table>" in rendered and "<pre><code>" in rendered
    assert 'href="https://example.com/guide"' in rendered
    assert "javascript:" not in rendered
    assert "<script>alert" not in rendered
    assert "&lt;script&gt;alert" in rendered
    assert "Guide" in rendered and "https://example.com/official" in rendered

    exported = client.post(f"/api/v1/admin/articles/{article_id}/export-preview", json=payload)
    assert exported.status_code == 200
    assert "Unsaved &lt;script&gt;Title&lt;/script&gt;" in exported.json()["html"]
    assert "최신 편집 소제목" in exported.json()["html"]
    with db_session_factory() as db:
        stored = db.get(Article, article_id)
        assert stored.title == "Stored title" and stored.body == "Stored body"


def test_article_editor_exposes_formatted_copy_and_korean_statuses(client, db_session_factory):
    with db_session_factory() as db:
        article = Article(
            title="편집 테스트 게시글",
            body="## 제목\n\n문단",
            status=ArticleStatus.REVIEW_PENDING,
            validation_status="AUTOMATED_CHECKS_PASSED",
        )
        db.add(article)
        db.commit()
        article_id = article.id
    page = client.get(f"/articles/{article_id}/edit")
    assert page.status_code == 200
    assert "티스토리 본문 복사" in page.text
    assert "HTML 소스 복사" in page.text
    assert "제목 복사" in page.text and "태그 복사" in page.text
    assert "ClipboardItem" in page.text and "navigator.clipboard.write" in page.text
    assert "text/html" in page.text and "text/plain" in page.text
    assert "저장하지 않은 변경 내용" in page.text
    assert "검토 대기" in page.text and "자동 형식 검사 통과" in page.text
    assert "독립 스크롤" in page.text


def test_article_preview_has_edit_and_publication_management_actions(client, db_session_factory):
    from datetime import UTC, datetime

    with db_session_factory() as db:
        article = Article(
            title="미리보기 관리 버튼 테스트",
            body="검토할 본문",
            status=ArticleStatus.APPROVED,
            fact_checked_at=datetime.now(UTC),
        )
        db.add(article)
        db.commit()
        article_id = article.id

    response = client.get(f"/articles/{article_id}")
    assert response.status_code == 200
    assert f'href="/articles/{article_id}/edit"' in response.text
    assert f'action="/articles/{article_id}/tistory/prepare"' in response.text
    assert "게시글 편집" in response.text and "티스토리 작성 준비" in response.text


def test_status_labels_preserve_api_values(client, db_session_factory):
    with db_session_factory() as db:
        article = Article(title="Status label test", status=ArticleStatus.REVIEW_PENDING)
        db.add(article)
        db.commit()
        article_id = article.id
    assert client.get(f"/articles/{article_id}/edit").status_code == 200
    page = client.get("/articles")
    assert "검토 대기" in page.text and "미발행" in page.text
    api = client.get("/api/v1/admin/articles")
    assert api.status_code == 200
    assert api.json()[0]["status"] == "REVIEW_PENDING"


def test_markdown_html_renderer_escapes_xss_and_rejects_script_links():
    from app.services.markdown_export import markdown_to_safe_html

    rendered = markdown_to_safe_html(
        "# Heading\n\n<script>alert(1)</script> [bad](javascript:alert(1))\n\n"
        "```python\nprint('<script>')\n```"
    )
    assert "<script>" not in rendered
    assert "&lt;script&gt;" in rendered
    assert "javascript:" not in rendered
    assert "<h1>Heading</h1>" in rendered


def test_markdown_table_is_exported_as_a_table():
    from app.services.markdown_export import markdown_to_safe_html

    rendered = markdown_to_safe_html("| Name | Value |\n| --- | --- |\n| A | B |\n| C | D |")
    assert rendered.count("<table>") == 1
    assert rendered.count("<tbody>") == 1
    assert rendered.count("<tr>") == 3
    assert rendered.count("</table>") == 1


def test_csrf_required_for_authenticated_json_updates(client, db_session_factory, monkeypatch):
    clear_login_failures("testclient")
    password = "strong local password 123"
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", hash_password(password))
    monkeypatch.setenv("APP_SESSION_SECRET", "x" * 48)
    client.app.state.test_auth_bypass = False
    get_settings.cache_clear()
    login_page = client.get("/login")
    csrf = login_page.text.split('name="_csrf" value="')[1].split('"')[0]
    assert client.post("/login", data={"_csrf": csrf, "password": password}, follow_redirects=False).status_code == 303
    with db_session_factory() as db:
        article = Article(title="Article title", body="Body")
        db.add(article)
        db.commit()
        article_id = article.id
    try:
        response = client.put(f"/api/v1/admin/articles/{article_id}", json={"title": "Changed"})
        assert response.status_code == 403
        preview = client.post(
            f"/api/v1/admin/articles/{article_id}/preview",
            json={"title": "Title", "body_markdown": "body", "seo_description": "", "official_sources": []},
        )
        assert preview.status_code == 403
        scheduler = client.put(
            "/api/v1/admin/scheduler",
            json={"collection_enabled": True, "collection_times": ["06:00", "18:00"]},
        )
        assert scheduler.status_code == 403
        scheduler = client.put(
            "/api/v1/admin/scheduler",
            headers={"X-CSRF-Token": csrf},
            json={"collection_enabled": True, "collection_times": ["06:00", "18:00"]},
        )
        assert scheduler.status_code == 200
        queue_control = client.put(
            "/api/v1/admin/worker-control",
            json={"queue_worker_enabled": True},
        )
        assert queue_control.status_code == 403
        queue_control = client.put(
            "/api/v1/admin/worker-control",
            headers={"X-CSRF-Token": csrf},
            json={"queue_worker_enabled": True},
        )
        assert queue_control.status_code == 200
    finally:
        get_settings.cache_clear()


def test_worker_token_and_single_active_job(client, db_session_factory, monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("APP_SESSION_SECRET", "w" * 48)
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", hash_password("strong local password 123"))
    monkeypatch.setenv("WORKER_TOKEN", "worker-token-that-is-at-least-32-chars-long")
    get_settings.cache_clear()
    client.app.state.test_auth_bypass = False
    with db_session_factory() as db:
        from app.models.records import GenerationJob, SourceItem

        first_source = SourceItem(source_name="OpenAI", title="first", url="https://openai.com/first")
        second_source = SourceItem(source_name="OpenAI", title="second", url="https://openai.com/second")
        db.add_all([first_source, second_source])
        db.flush()
        db.add_all([
            GenerationJob(status="AWAITING_HOST_CLI", source_item_id=first_source.id, prompt="first"),
            GenerationJob(status="AWAITING_HOST_CLI", source_item_id=second_source.id, prompt="second"),
        ])
        db.commit()
    try:
        assert client.post("/api/v1/worker/claim-next").status_code == 401
        assert client.get("/api/v1/worker/queue/status").status_code == 401
        headers = {"Authorization": "Bearer worker-token-that-is-at-least-32-chars-long"}
        heartbeat = client.post(
            "/api/v1/worker/status",
            headers=headers,
            json={"available": True, "chatgpt_authenticated": True},
        )
        assert heartbeat.status_code == 200
        assert client.get("/api/v1/worker/queue/status", headers=headers).json()["enabled"] is False
        claimed = client.post("/api/v1/worker/claim-next", headers=headers)
        assert claimed.status_code == 200 and claimed.json()["prompt"] == "first"
        assert client.post("/api/v1/worker/claim-next", headers=headers).status_code == 409
        assert client.get("/api/v1/admin/articles").status_code == 401
    finally:
        get_settings.cache_clear()


def test_admin_secret_helper_runs_from_scripts_directory():
    password = secrets.token_urlsafe(24)
    repository = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, str(repository / "scripts" / "create_admin_secrets.py")],
        input=password + "\n",
        capture_output=True,
        check=False,
        cwd=repository,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0
    values = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    password_hash = values["ADMIN_PASSWORD_HASH"].strip("'")
    assert verify_password(password, password_hash)
    assert len(values["APP_SESSION_SECRET"]) >= 32
    assert len(values["WORKER_TOKEN"]) >= 32


def test_admin_secret_helper_accepts_eight_character_password():
    repository = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, str(repository / "scripts" / "create_admin_secrets.py")],
        input="A8long!x\n",
        capture_output=True,
        check=False,
        cwd=repository,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0
    assert "ADMIN_PASSWORD_HASH" in result.stdout


def test_admin_secret_helper_rejects_password_shorter_than_eight_characters():
    repository = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, str(repository / "scripts" / "create_admin_secrets.py")],
        input="Short7!\n",
        capture_output=True,
        check=False,
        cwd=repository,
        text=True,
        timeout=10,
    )
    assert result.returncode != 0
    assert "at least 8 characters" in result.stderr


def test_codex_host_worker_cli_loads_project_package():
    repository = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, str(repository / "scripts" / "run_codex_job.py"), "invalid"],
        capture_output=True,
        check=False,
        cwd=repository,
        text=True,
        timeout=10,
    )
    assert result.returncode == 2
    assert "Usage:" in result.stdout
