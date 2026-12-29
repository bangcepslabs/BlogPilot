"""Fail-closed checks for operator-approved release deployment identities."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.records import OperationalEvent

_TAG = re.compile(r"^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
_SHA = re.compile(r"^[0-9a-f]{40}$")


def _record(event: OperationalEvent) -> dict:
    try:
        value = json.loads(event.details)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def release_approval_ready(db: Session, *, tag: str, sha: str) -> bool:
    if not _TAG.fullmatch(tag) or not _SHA.fullmatch(sha):
        return False
    expected = json.dumps({"tag": tag, "sha": sha, "checks": "SUCCESS"}, separators=(",", ":"))
    approval = db.scalar(
        select(OperationalEvent)
        .where(
            OperationalEvent.kind == "DEPLOY_APPROVED",
            OperationalEvent.details == expected,
            OperationalEvent.status == "OPEN",
        )
        .order_by(OperationalEvent.occurred_at.desc())
        .limit(1)
    )
    if approval is None:
        return False
    approval_time = _utc(approval.occurred_at)
    for event in db.scalars(
        select(OperationalEvent)
        .where(OperationalEvent.kind.in_(["DEPLOY_FAILED", "DEPLOY_SUCCEEDED"]))
        .order_by(OperationalEvent.occurred_at.desc())
        .limit(200)
    ):
        value = _record(event)
        if value.get("tag") != tag or value.get("sha") != sha:
            continue
        if event.kind == "DEPLOY_SUCCEEDED":
            return False
        if event.kind == "DEPLOY_FAILED" and _utc(event.occurred_at) >= approval_time:
            return False
    return True
