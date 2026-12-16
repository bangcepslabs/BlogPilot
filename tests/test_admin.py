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
        from app.models.records import GenerationJob

        db.add_all([
            GenerationJob(status="AWAITING_HOST_CLI", prompt="first"),
            GenerationJob(status="AWAITING_HOST_CLI", prompt="second"),
        ])
        db.commit()
    try:
        assert client.post("/api/v1/worker/claim-next").status_code == 401
        headers = {"Authorization": "Bearer worker-token-that-is-at-least-32-chars-long"}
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
