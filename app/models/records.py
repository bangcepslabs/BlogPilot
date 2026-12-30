from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def now():
    return datetime.now(UTC)


class Topic(Base):
    __tablename__ = "topics"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")


class ArticleSource(Base):
    __tablename__ = "article_sources"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"))
    citation: Mapped[str] = mapped_column(Text)
    article = relationship("Article", back_populates="sources")


class GenerationJob(Base):
    __tablename__ = "generation_jobs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(40), default="QUEUED")
    source_item_id: Mapped[int | None] = mapped_column(ForeignKey("source_items.id"), nullable=True)
    prompt: Mapped[str] = mapped_column(Text, default="")
    evidence_snapshot: Mapped[str] = mapped_column(Text, default="")
    output: Mapped[str] = mapped_column(Text, default="")
    error_message: Mapped[str] = mapped_column(Text, default="")
    approved_for_queue: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_for_queue_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class SchedulerConfig(Base):
    __tablename__ = "scheduler_config"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    collection_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    collection_times: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["06:00", "18:00"])
    timezone: Mapped[str] = mapped_column(String(40), default="Asia/Seoul")
    ai_generation_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_generation_times: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["09:00"])
    ai_generation_support_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    queue_worker_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    publisher_auto_queue_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    automation_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    automatic_approval_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    automatic_approval_initialized: Mapped[bool] = mapped_column(Boolean, default=False)
    minimum_recommendation_score: Mapped[int] = mapped_column(Integer, default=65)
    source_max_age_hours: Mapped[int] = mapped_column(Integer, default=168)
    daily_generation_limit: Mapped[int] = mapped_column(Integer, default=2)
    daily_scheduled_generation_limit: Mapped[int] = mapped_column(Integer, default=1)
    daily_publication_limit: Mapped[int] = mapped_column(Integer, default=1)
    automatic_publication_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    publication_mode: Mapped[str] = mapped_column(String(24), default="MANUAL")
    publication_times: Mapped[list[str]] = mapped_column(JSON, default=lambda: ["10:00"])
    discord_notifications_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class ScheduledRun(Base):
    __tablename__ = "scheduled_runs"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_scheduled_runs_idempotency_key"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(100))
    task_kind: Mapped[str] = mapped_column(String(40), index=True)
    source_item_id: Mapped[int | None] = mapped_column(ForeignKey("source_items.id"), nullable=True)
    scheduled_for: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="RUNNING")
    result_summary: Mapped[str] = mapped_column(Text, default="{}")
    error_message: Mapped[str] = mapped_column(String(120), default="")


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeat"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    state: Mapped[str] = mapped_column(String(30), default="OFFLINE")
    available: Mapped[bool] = mapped_column(Boolean, default=False)
    chatgpt_authenticated: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    queue_state: Mapped[str] = mapped_column(String(30), default="STOPPED")
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DailyAIUsage(Base):
    __tablename__ = "daily_ai_usage"
    usage_date: Mapped[str] = mapped_column(String(10), primary_key=True)
    reserved_count: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class AIRequestReservation(Base):
    __tablename__ = "ai_request_reservations"
    __table_args__ = (
        UniqueConstraint("generation_job_id", name="uq_ai_request_reservations_job"),
        UniqueConstraint("source_item_id", name="uq_ai_request_reservations_source"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    generation_job_id: Mapped[int] = mapped_column(ForeignKey("generation_jobs.id"))
    source_item_id: Mapped[int] = mapped_column(ForeignKey("source_items.id"))
    usage_date: Mapped[str] = mapped_column(String(10), index=True)
    status: Mapped[str] = mapped_column(String(30), default="RESERVED")
    reserved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class FeedSource(Base):
    __tablename__ = "feed_sources"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    url: Mapped[str] = mapped_column(String(500), unique=True)
    category: Mapped[str] = mapped_column(String(100))
    enabled: Mapped[bool] = mapped_column(default=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(String(500), default="")


class SourceItem(Base):
    __tablename__ = "source_items"
    __table_args__ = (UniqueConstraint("url", name="uq_source_items_url"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_name: Mapped[str] = mapped_column(String(120), index=True)
    title: Mapped[str] = mapped_column(String(500))
    url: Mapped[str] = mapped_column(String(2000))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    summary: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(100), default="")


class LegacyPost(Base):
    """Titles and URLs imported for pre-BlogPilot duplicate checks."""

    __tablename__ = "legacy_posts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(500))
    url: Mapped[str] = mapped_column(String(2000))
    normalized_title: Mapped[str] = mapped_column(String(500), index=True)
    normalized_url: Mapped[str] = mapped_column(String(2000), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ValidationResult(Base):
    __tablename__ = "validation_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"))
    result: Mapped[str] = mapped_column(String(40))
    details: Mapped[str] = mapped_column(Text, default="")


class PublicationLog(Base):
    __tablename__ = "publication_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"))
    outcome: Mapped[str] = mapped_column(String(40))
    details: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class OperationalEvent(Base):
    __tablename__ = "operational_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_key: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    kind: Mapped[str] = mapped_column(String(60), index=True)
    severity: Mapped[str] = mapped_column(String(20), default="WARNING")
    related_job_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="OPEN", index=True)
    details: Mapped[str] = mapped_column(String(1000), default="")
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TistoryPublisherHeartbeat(Base):
    __tablename__ = "tistory_publisher_heartbeat"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    state: Mapped[str] = mapped_column(String(30), default="OFFLINE")
    headless: Mapped[bool] = mapped_column(Boolean, default=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    action: Mapped[str] = mapped_column(String(100))
    entity: Mapped[str] = mapped_column(String(100))
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ArticleRevision(Base):
    __tablename__ = "article_revisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), index=True)
    action: Mapped[str] = mapped_column(String(40))
    snapshot: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
