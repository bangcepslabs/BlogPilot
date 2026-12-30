"""Small in-container control used by deploy_release.sh; run as the app UID."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime

from sqlalchemy import inspect as sqlalchemy_inspect
from sqlalchemy import or_, select, text

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models.records import GenerationJob, PublicationLog, SchedulerConfig
from app.services.deployment_approval import release_approval_ready
from app.services.operational_events import record_event


def snapshot(db):
    config_columns = {
        column["name"] for column in sqlalchemy_inspect(db.get_bind()).get_columns("scheduler_config")
    }
    config_values = db.execute(
        text(
            "SELECT automation_paused, "
            + ("automatic_publication_enabled" if "automatic_publication_enabled" in config_columns else "0")
            + " AS automatic_publication_enabled, "
            + ("publication_mode" if "publication_mode" in config_columns else "'MANUAL'")
            + " AS publication_mode "
            + " FROM scheduler_config WHERE id = 1"
        )
    ).mappings().first()
    active_ai = db.scalar(
        select(GenerationJob.id).where(GenerationJob.status == "HOST_CLI_RUNNING").limit(1)
    )
    active_publisher = db.scalar(
        select(PublicationLog.id)
        .where(
            PublicationLog.outcome == "PUBLISHING",
            or_(
                PublicationLog.details == "PLAYWRIGHT_CLAIMED: no save or publish",
                PublicationLog.details.like("AUTO_PUBLICATION_CLAIMED:%"),
                PublicationLog.details.like("AUTO_PUBLICATION_SUBMIT_INTENT:%"),
            ),
        )
        .limit(1)
    )
    migration = db.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one_or_none()
    return {
        "automation_paused": bool(config_values["automation_paused"]) if config_values else False,
        "automatic_publication_enabled": bool(config_values["automatic_publication_enabled"]) if config_values else False,
        "publication_mode": config_values["publication_mode"] if config_values else "MANUAL",
        "host_auto_publish": bool(get_settings().auto_publish),
        "active_ai": active_ai is not None,
        "active_publisher": active_publisher is not None,
        "migration": migration,
    }


def main() -> None:
    with SessionLocal() as session:
        action = os.environ.get("BLOGPILOT_DEPLOY_ACTION", "state")
        if action == "pause":
            config = session.get(SchedulerConfig, 1)
            if config is None:
                raise SystemExit("scheduler config is missing; refusing deployment")
            previous = bool(config.automation_paused)
            config.automation_paused = True
            session.commit()
            result = {**snapshot(session), "previous_paused": previous}
        elif action == "restore":
            value = os.environ.get("BLOGPILOT_DEPLOY_PREVIOUS_PAUSED")
            if value not in {"0", "1"}:
                raise SystemExit("invalid prior pause state")
            config = session.get(SchedulerConfig, 1)
            if config is None:
                raise SystemExit("scheduler config is missing")
            config.automation_paused = value == "1"
            session.commit()
            result = snapshot(session)
        elif action == "state":
            result = snapshot(session)
        elif action == "release-approval":
            tag = os.environ.get("BLOGPILOT_RELEASE_TAG", "")
            sha = os.environ.get("BLOGPILOT_RELEASE_SHA", "")
            if not tag.startswith("v") or len(sha) != 40:
                raise SystemExit("invalid release identity")
            result = {"approved": release_approval_ready(session, tag=tag, sha=sha), "tag": tag, "sha": sha}
        elif action == "event":
            kind = os.environ.get("BLOGPILOT_DEPLOY_EVENT_KIND", "")
            severity = os.environ.get("BLOGPILOT_DEPLOY_EVENT_SEVERITY", "")
            tag = os.environ.get("BLOGPILOT_RELEASE_TAG", "")
            sha = os.environ.get("BLOGPILOT_RELEASE_SHA", "")
            deployment_details = os.environ.get("BLOGPILOT_DEPLOY_EVENT_DETAILS", "")
            if kind not in {"DEPLOY_SUCCEEDED", "DEPLOY_FAILED"} or severity not in {"INFO", "ERROR"}:
                raise SystemExit("invalid deployment event")
            event_key = f"deploy:{kind.lower()}:{datetime.now(UTC).isoformat()}"
            record_event(
                session,
                event_key=event_key,
                kind=kind,
                severity=severity,
                details=json.dumps({
                    "tag": tag,
                    "sha": sha,
                    "summary": "Release deployment completed" if kind == "DEPLOY_SUCCEEDED" else "Release deployment failed; inspect the protected host log",
                    "operator_details": deployment_details[:120],
                }, separators=(",", ":")),
            )
            session.commit()
            result = {"event": kind, "recorded": True}
        else:
            raise SystemExit("unknown deployment action")
        print(json.dumps(result, separators=(",", ":")))


if __name__ == "__main__":
    main()
