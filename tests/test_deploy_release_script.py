from __future__ import annotations

from pathlib import Path

from sqlalchemy import text

from app.models.article import Article
from app.models.records import PublicationLog, SchedulerConfig
from scripts.deploy_runtime_control import snapshot

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "deploy_release.sh"


def test_deploy_release_keeps_production_defaults_and_allows_isolated_targets():
    source = SCRIPT.read_text(encoding="utf-8")

    expected_defaults = {
        "BLOGPILOT_APP_CONTAINER": "blogpilot_app",
        "BLOGPILOT_APP_IMAGE_REPOSITORY": "blogpilot-app",
        "BLOGPILOT_APP_UID_GID": "999:102",
        "BLOGPILOT_APP_HEALTH_URL": "http://127.0.0.1:8091/health",
        "BLOGPILOT_DEPLOY_STATE_DIR": "/var/lib/blogpilot-deploy",
        "BLOGPILOT_BACKUP_DIRECTORY": "/mnt/backup/blogpilot/automated",
        "BLOGPILOT_BACKUP_ENV_FILE": "/etc/blogpilot/backup.env",
        "BLOGPILOT_BACKUP_SERVICE": "blogpilot-backup.service",
        "BLOGPILOT_WORKER_SERVICE": "blogpilot-worker.service",
        "BLOGPILOT_PUBLISHER_SERVICE": "blogpilot-tistory-publisher.service",
        "BLOGPILOT_CODEX_UNIT_GLOB": "blogpilot-codex@*.service",
    }

    for key, default in expected_defaults.items():
        assert f'${{{key}:-{default}}}' in source

    assert 'BLOGPILOT_DEPLOY_COMPOSE_FILE' in source
    assert 'BLOGPILOT_DEPLOY_RUNTIME_CONTROL_SCRIPT' in source
    assert '${BLOGPILOT_DEPLOY_HEALTH_CHECK_ATTEMPTS:-60}' in source


def test_deploy_release_retains_fail_closed_release_and_database_rollback_guards():
    source = SCRIPT.read_text(encoding="utf-8")

    assert '[[ "$EXPECTED_SHA" =~ ^[0-9a-f]{40}$ ]]' in source
    assert '[[ "${BLOGPILOT_AUTO_DEPLOY_ENABLED:-false}" == "true" ]]' in source
    assert 'if [[ -n "$OLD_IMAGE" && "$current_migration" == "$PREVIOUS_MIGRATION" ]]' in source
    assert 'Database is preserved; no database restore is attempted.' in source
    assert 'leaving automation paused and workers stopped for attended recovery.' in source
    assert 'Health-check attempts must be an integer from 1 to 60.' in source


def test_root_deployment_uses_direct_docker_and_systemd_commands():
    source = SCRIPT.read_text(encoding="utf-8")

    assert 'if [[ "$(id -u)" -eq 0 ]]; then "$@"; else sudo "$@"; fi' in source
    assert 'docker_run() { host_run docker "$@"; }' in source
    assert 'systemctl_run() { host_run systemctl "$@"; }' in source


def test_deployment_preserves_automatic_publication_settings_without_weakening_paid_guards():
    source = SCRIPT.read_text(encoding="utf-8")

    assert 'PREVIOUS_AUTO_PUBLISH=' in source
    assert 'PREVIOUS_AUTO_PUBLICATION_CONFIGURED=' in source
    assert 'PREVIOUS_PUBLICATION_MODE=' in source
    assert '[[ "$AUTO_PUBLISH" == "$PREVIOUS_AUTO_PUBLISH" ]]' in source
    assert '[[ "$API_FALLBACK" == "False" && "$AUTO_CREDIT" == "False" && "$IMAGE_GENERATION" == "False" ]]' in source
    assert '[[ "$SAFETY" == "False False False False" ]]' not in source


def test_deploy_snapshot_drains_automatic_publisher_claims(db_session_factory):
    with db_session_factory() as db:
        db.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32))"))
        db.execute(text("INSERT INTO alembic_version(version_num) VALUES ('fixture')"))
        db.add(SchedulerConfig(id=1, automatic_publication_enabled=True, publication_mode="AUTO_PUBLIC"))
        article = Article(title="In-flight", publication_status="PUBLISHING")
        db.add(article)
        db.flush()
        db.add(PublicationLog(
            article_id=article.id,
            outcome="PUBLISHING",
            details="AUTO_PUBLICATION_CLAIMED:AUTO_PUBLIC",
        ))
        db.commit()

        state = snapshot(db)

        assert state["active_publisher"] is True


def test_deploy_snapshot_supports_v043_schema_before_publication_settings_migration(db_session_factory):
    with db_session_factory() as db:
        db.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32))"))
        db.execute(text("INSERT INTO alembic_version(version_num) VALUES ('final_auto_settings_20261229')"))
        db.execute(text("ALTER TABLE scheduler_config DROP COLUMN publication_times"))
        db.execute(text("ALTER TABLE scheduler_config DROP COLUMN publication_mode"))
        db.execute(text("ALTER TABLE scheduler_config DROP COLUMN automatic_publication_enabled"))
        db.commit()

        state = snapshot(db)

        assert state["automatic_publication_enabled"] is False
        assert state["publication_mode"] == "MANUAL"
        assert state["migration"] == "final_auto_settings_20261229"

