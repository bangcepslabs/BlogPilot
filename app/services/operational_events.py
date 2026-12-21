from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.records import OperationalEvent

SEVERITIES = {"INFO", "WARNING", "ERROR", "CRITICAL"}


class AlertSink:
    """Notification boundary. This implementation deliberately sends nothing externally."""

    def emit(self, event: OperationalEvent) -> None:
        return None


def record_event(
    db: Session, *, event_key: str, kind: str, severity: str, details: str = "",
    related_job_id: int | None = None, now: datetime | None = None,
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
    AlertSink().emit(event)
    return event


def prune_resolved_events(db: Session, *, retention_days: int = 90, now: datetime | None = None) -> int:
    cutoff = (now or datetime.now(UTC)) - timedelta(days=max(1, min(retention_days, 3650)))
    rows = list(db.scalars(select(OperationalEvent).where(
        OperationalEvent.status == "RESOLVED", OperationalEvent.resolved_at < cutoff
    )))
    for row in rows:
        db.delete(row)
    return len(rows)
