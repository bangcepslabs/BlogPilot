from datetime import UTC, datetime, timedelta

from sqlalchemy import event as sa_event
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.orm import Session as ORMSession

from app.core.config import get_settings
from app.models.records import OperationalEvent, SchedulerConfig
from app.services.discord_notifications import DiscordWebhookAlertSink

SEVERITIES = {"INFO", "WARNING", "ERROR", "CRITICAL"}


class AlertSink:
    """Notification boundary; the optional webhook is strictly best effort."""

    def emit(self, webhook_url: str, payload: dict) -> None:
        DiscordWebhookAlertSink(webhook_url).emit(payload)


@sa_event.listens_for(ORMSession, "after_commit")
def _deliver_committed_notifications(session: ORMSession) -> None:
    pending = session.info.pop("blogpilot_pending_notifications", [])
    sink = AlertSink()
    for webhook_url, payload in pending:
        sink.emit(webhook_url, payload)


@sa_event.listens_for(ORMSession, "after_rollback")
def _discard_rolled_back_notifications(session: ORMSession) -> None:
    session.info.pop("blogpilot_pending_notifications", None)


def record_event(
    db: Session, *, event_key: str, kind: str, severity: str, details: str = "",
    related_job_id: int | None = None, now: datetime | None = None, notify: bool = True,
) -> OperationalEvent:
    if severity not in SEVERITIES or not event_key or len(event_key) > 160:
        raise ValueError("invalid operational event")
    existing = db.scalar(select(OperationalEvent).where(OperationalEvent.event_key == event_key))
    if existing:
        return existing
    event = OperationalEvent(event_key=event_key, kind=kind[:60], severity=severity,
                             related_job_id=related_job_id, details=details[:1000],
                             occurred_at=now or datetime.now(UTC))
    db.add(event)
    db.flush()
    if severity in {"ERROR", "CRITICAL"}:
        cutoff = event.occurred_at - timedelta(minutes=30)
        repeats = db.scalar(select(func.count(OperationalEvent.id)).where(
            OperationalEvent.kind == kind, OperationalEvent.severity.in_(["ERROR", "CRITICAL"]),
            OperationalEvent.occurred_at >= cutoff, OperationalEvent.status == "OPEN",
        )) or 0
        if repeats >= 5:
            config = db.get(SchedulerConfig, 1)
            if config is not None:
                config.automation_paused = True
    config = db.get(SchedulerConfig, 1)
    webhook_url = get_settings().discord_webhook_url.strip()
    if config is not None and config.discord_notifications_enabled and webhook_url and (
        notify or severity in {"ERROR", "CRITICAL"}
    ):
        content = f"BlogPilot {severity}: {kind[:60]}"
        if related_job_id is not None:
            content += f" (job #{related_job_id})"
        db.info.setdefault("blogpilot_pending_notifications", []).append(
            (webhook_url, {"content": content[:500], "allowed_mentions": {"parse": []}})
        )
    return event


def prune_resolved_events(db: Session, *, retention_days: int = 90, now: datetime | None = None) -> int:
    cutoff = (now or datetime.now(UTC)) - timedelta(days=max(1, min(retention_days, 3650)))
    rows = list(db.scalars(select(OperationalEvent).where(
        OperationalEvent.status == "RESOLVED", OperationalEvent.resolved_at < cutoff
    )))
    for row in rows:
        db.delete(row)
    return len(rows)
