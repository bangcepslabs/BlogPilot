from __future__ import annotations

from pathlib import Path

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

