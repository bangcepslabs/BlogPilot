"""Small in-container control used by deploy_release.sh; run as the app UID."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime

from sqlalchemy import select, text

from app.db.session import SessionLocal
from app.models.records import GenerationJob, PublicationLog, SchedulerConfig
from app.services.operational_events import record_event


def snapshot(db):
    config = db.get(SchedulerConfig, 1)
    active_ai = db.scalar(
        select(GenerationJob.id).where(GenerationJob.status == "HOST_CLI_RUNNING").limit(1)
    )
    active_publisher = db.scalar(
        select(PublicationLog.id)
        .where(
            PublicationLog.outcome == "PUBLISHING",
            PublicationLog.details == "PLAYWRIGHT_CLAIMED: no save or publish",
        )
        .limit(1)
    )
    migration = db.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar_one_or_none()
    return {
        "automation_paused": bool(config.automation_paused) if config else False,
        "active_ai": active_ai is not None,
        "active_publisher": active_publisher is not None,
        "migration": migration,
    }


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
    elif action == "event":
        kind = os.environ.get("BLOGPILOT_DEPLOY_EVENT_KIND", "")
        severity = os.environ.get("BLOGPILOT_DEPLOY_EVENT_SEVERITY", "")
        if kind not in {"DEPLOY_SUCCEEDED", "DEPLOY_FAILED"} or severity not in {"INFO", "ERROR"}:
            raise SystemExit("invalid deployment event")
        event_key = f"deploy:{kind.lower()}:{datetime.now(UTC).isoformat()}"
        record_event(
            session,
            event_key=event_key,
            kind=kind,
            severity=severity,
            details="Release deployment completed" if kind == "DEPLOY_SUCCEEDED" else "Release deployment failed; inspect the protected host log",
        )
        session.commit()
        result = {"event": kind, "recorded": True}
    else:
        raise SystemExit("unknown deployment action")
    print(json.dumps(result, separators=(",", ":")))
