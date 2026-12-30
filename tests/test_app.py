import shutil
import socket
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import Base, get_db
from app.main import create_app
from app.models.article import Article, ArticleStatus
from app.models.records import PublicationLog, TistoryPublisherHeartbeat
from app.services.ai.providers import DisabledAIProvider, MockAIProvider
from app.version import APP_VERSION


def test_application_starts():
    with TestClient(create_app()) as client:
        assert client.get("/health").status_code == 200


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready(client):
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}


def test_readiness_fails_when_database_fails(client):
    def broken_db():
        class BrokenSession:
            def execute(self, *_args, **_kwargs):
                raise OperationalError("SELECT 1", {}, RuntimeError("database unavailable"))

            def close(self):
                pass

        yield BrokenSession()

    client.app.dependency_overrides[get_db] = broken_db
    with TestClient(client.app, raise_server_exceptions=False) as failing_client:
        response = failing_client.get("/ready")
    assert response.status_code == 500


def test_system_status_is_safe(client):
    response = client.get("/api/v1/system/status")
    assert response.status_code == 200
    assert response.json()["ai_provider"] == "disabled"
    assert response.json()["version"] == APP_VERSION
    assert response.json()["external_ai_enabled"] is False
    assert response.json()["auto_publish"] is False
    assert response.json()["collection_times"] == ["06:00", "18:00"]
    assert response.json()["ai_generation_schedule_enabled"] is False
    assert response.json()["scheduler_state"] == "STOPPED"
    assert response.json()["collection_schedule_state"] == "DISABLED"
    assert response.json()["generation_schedule_state"] == "DISABLED"
    assert response.json()["worker_status"] == "offline"
    for forbidden in ("token", "ACCESS_TOKEN", "DATABASE_URL", "/srv/blogpilot", "secret"):
        assert forbidden.lower() not in response.text.lower()


def test_system_status_exposes_safe_publisher_state_and_history(client, db_session_factory):
    now = datetime.now(UTC)
    with db_session_factory() as db:
        article = Article(
            title="Publisher status fixture",
            publication_status="PUBLISH_UNCERTAIN",
        )
        db.add(article)
        db.flush()
        db.add(TistoryPublisherHeartbeat(id=1, state="AUTH_REQUIRED", checked_at=now))
        db.add(PublicationLog(article_id=article.id, outcome="PUBLISH_UNCERTAIN", details="private test detail"))
        db.commit()

    response = client.get("/api/v1/system/status")
    assert response.status_code == 200
    status = response.json()
    assert status["publisher_status"] == "AUTH_REQUIRED"
    assert status["publisher_last_seen_at"]
    assert status["publisher_pending_jobs"] == 0
    assert status["publisher_uncertain_jobs"] == 1
    assert status["publisher_last_failure_at"]
    assert status["automatic_publication"] is False
    assert "private test detail" not in response.text


def test_admin_dashboard_renders(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "BlogPilot" in response.text
    assert f"v{APP_VERSION}" in response.text
    assert "시스템 상태" in response.text
    assert "데이터베이스" in response.text and "정상" in response.text


def test_operations_page_localizes_worker_state(client):
    response = client.get("/operations")
    assert response.status_code == 200
    assert "Codex worker 상태: 오프라인" in response.text
    assert "예약 엔진: 중지" in response.text
    assert "소재 수집: 비활성" in response.text
    assert "예약 AI 생성: 비활성" in response.text


def test_article_data_can_be_saved_and_read(db_session_factory):
    with db_session_factory() as db:
        article = Article(
            title="Phase 1 verification fixture", body="temporary", status=ArticleStatus.DRAFT
        )
        db.add(article)
        db.commit()
        article_id = article.id
    with db_session_factory() as db:
        found = db.scalar(select(Article).where(Article.id == article_id))
        assert found is not None and found.title == "Phase 1 verification fixture"
        db.delete(found)
        db.commit()


def test_sqlite_snapshot_integrity_and_file_restore_preserve_blogpilot_article(tmp_path):
    source_path = tmp_path / "source.sqlite3"
    snapshot_path = tmp_path / "snapshot.sqlite3"
    restored_path = tmp_path / "restored.sqlite3"
    source_engine = create_engine(f"sqlite:///{source_path}")
    Base.metadata.create_all(source_engine)
    with Session(source_engine) as db:
        article = Article(
            title="백업 복원 검증 게시글",
            body="SQLite 스냅샷을 복원한다.",
            meta_description="백업 검증용 설명",
            category="서버 인프라",
        )
        db.add(article)
        db.commit()
        article_id = article.id
    with sqlite3.connect(source_path) as connection:
        connection.execute("VACUUM INTO ?", (str(snapshot_path),))
    source_engine.dispose()

    snapshot = sqlite3.connect(snapshot_path)
    assert snapshot.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    snapshot.close()
    shutil.copy2(snapshot_path, restored_path)

    restored = sqlite3.connect(restored_path)
    assert restored.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    restored.close()
    restored_engine = create_engine(f"sqlite:///{restored_path}")
    with Session(restored_engine) as db:
        restored_article = db.get(Article, article_id)
        assert restored_article is not None
        assert restored_article.title == "백업 복원 검증 게시글"
        assert restored_article.body == "SQLite 스냅샷을 복원한다."
    restored_engine.dispose()


def test_alembic_upgrade_downgrade_upgrade(tmp_path):
    db_path = tmp_path / "migration.sqlite3"
    env = {**__import__("os").environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}"}
    for action in ("upgrade", "downgrade", "upgrade"):
        revision = "head" if action == "upgrade" else "base"
        subprocess.run(
            [sys.executable, "-m", "alembic", action, revision],
            check=True,
            env=env,
            capture_output=True,
            text=True,
        )
    from sqlalchemy import create_engine, inspect

    engine = create_engine(env["DATABASE_URL"])
    assert {
        "articles", "topics", "alembic_version", "feed_sources", "source_items",
        "scheduler_config", "scheduled_runs", "worker_heartbeat", "daily_ai_usage",
        "ai_request_reservations",
    }.issubset(
        set(inspect(engine).get_table_names())
    )
    assert {"meta_description", "tags", "generated_at", "validation_status", "publication_status", "publication_url", "fact_checked_at", "deleted_at", "approved_at"}.issubset(
        {column["name"] for column in inspect(engine).get_columns("articles")}
    )
    assert "created_at" in {column["name"] for column in inspect(engine).get_columns("publication_logs")}
    engine.dispose()


def test_phase_4_rows_survive_phase_5_2_migration(tmp_path):
    db_path = tmp_path / "preserve.sqlite3"
    env = {**__import__("os").environ, "DATABASE_URL": f"sqlite:///{db_path.as_posix()}"}
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "0003_admin_review"],
        check=True, env=env, capture_output=True, text=True,
    )
    from sqlalchemy import create_engine, inspect, text

    engine = create_engine(env["DATABASE_URL"])
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO source_items (source_name,title,url,published_at,collected_at,summary,category) "
            "VALUES ('GitHub Blog','Preserved source','https://github.blog/preserved',NULL,'2026-12-16 00:00:00','summary','개발')"
        ))
        connection.execute(text(
            "INSERT INTO generation_jobs (status,source_item_id,prompt,evidence_snapshot,output,error_message,created_at) "
            "VALUES ('REVIEW_PENDING',1,'prompt','evidence','output','', '2026-12-16 00:00:00')"
        ))
        connection.execute(text(
            "INSERT INTO articles (title,body,meta_description,category,tags,status,validation_status,created_at,updated_at,publication_status) "
            "VALUES ('Preserved article','body','description','개발','[]','REVIEW_PENDING','NEEDS_REVIEW','2026-12-16 00:00:00','2026-12-16 00:00:00','NOT_PUBLISHED')"
        ))
    engine.dispose()
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        check=True, env=env, capture_output=True, text=True,
    )
    engine = create_engine(env["DATABASE_URL"])
    with engine.connect() as connection:
        assert connection.execute(text("SELECT title FROM source_items WHERE id=1")).scalar_one() == "Preserved source"
        assert connection.execute(text("SELECT status FROM generation_jobs WHERE id=1")).scalar_one() == "REVIEW_PENDING"
        assert connection.execute(text("SELECT title FROM articles WHERE id=1")).scalar_one() == "Preserved article"
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "publisher_draft_identity_20261230"
        assert "tistory_publisher_heartbeat" in inspect(engine).get_table_names()
        schedule = connection.execute(
            text("SELECT collection_enabled, collection_times, ai_generation_enabled, queue_worker_enabled FROM scheduler_config WHERE id=1")
        ).one()
        assert schedule[0] == 0 and schedule[1] == '["06:00","18:00"]' and schedule[2] == 0 and schedule[3] == 0
        assert connection.execute(text("SELECT approved_for_queue FROM generation_jobs WHERE id=1")).scalar_one() == 0
    engine.dispose()


def test_mock_provider_works_without_network():
    assert "no network request" in MockAIProvider().generate("hello")


def test_mock_provider_is_allowed_in_test_environment():
    assert Settings(app_env="test", ai_provider="mock").ai_provider == "mock"


@pytest.mark.parametrize("app_env", ["development", "production"])
def test_mock_provider_is_rejected_outside_test_environment(app_env):
    with pytest.raises(ValidationError, match="only in the test environment"):
        Settings(app_env=app_env, ai_provider="mock")


def test_disabled_provider_blocks_generation():
    with pytest.raises(RuntimeError, match="disabled"):
        DisabledAIProvider().generate("test")


def test_application_and_providers_do_not_open_external_connections(client, monkeypatch):
    def blocked(*_args, **_kwargs):
        raise AssertionError("network connection attempted during offline tests")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(httpx.Client, "send", blocked)
    assert client.get("/health").status_code == 200
    with pytest.raises(RuntimeError, match="disabled"):
        DisabledAIProvider().generate("offline only")


@pytest.mark.parametrize(
    "unsafe",
    [
        {"ai_external_requests_enabled": True},
        {"allow_paid_api": True},
        {"allow_api_fallback": True},
        {"allow_auto_credit_purchase": True},
        {"image_generation": True},
        {"ai_provider": "openai"},
    ],
)
def test_unsafe_configuration_is_rejected(unsafe):
    with pytest.raises(ValidationError):
        Settings(**unsafe)


def test_auto_publish_host_gate_can_be_explicitly_enabled_but_defaults_off():
    assert Settings().auto_publish is False
    assert Settings(auto_publish=True).auto_publish is True
