from pydantic import BaseModel, Field


class SystemStatus(BaseModel):
    version: str
    service: str
    database: str
    ai_provider: str
    scheduler_enabled: bool
    auto_publish: bool
    external_ai_enabled: bool
    collection_enabled: bool = False
    collection_times: list[str] = Field(default_factory=lambda: ["06:00", "18:00"])
    timezone: str = "Asia/Seoul"
    scheduler_running: bool = False
    scheduler_state: str = "STOPPED"
    collection_schedule_state: str = "DISABLED"
    generation_schedule_state: str = "DISABLED"
    last_collection_at: str | None = None
    next_collection_at: str | None = None
    pending_jobs: int = 0
    current_generation_status: str = "idle"
    last_success_at: str | None = None
    last_failure_at: str | None = None
    last_generation_success_at: str | None = None
    last_generation_failure_at: str | None = None
    today_generation_count: int = 0
    daily_generation_limit: int = 2
    daily_scheduled_generation_limit: int = 1
    daily_publication_limit: int = 1
    minimum_recommendation_score: int = 65
    source_max_age_hours: int = 168
    worker_status: str = "offline"
    worker_queue_state: str = "OFFLINE"
    worker_last_seen_at: str | None = None
    queue_worker_enabled: bool = False
    generation_counts: dict[str, int] = Field(default_factory=lambda: {"queued": 0, "running": 0, "succeeded": 0, "failed": 0})
    ai_generation_schedule_enabled: bool = False
    automatic_approval_enabled: bool = False
    discord_notifications_enabled: bool = False
    discord_webhook_configured: bool = False
    automatic_publisher_queue_enabled: bool = False
    automatic_publication_enabled: bool = False
    automation_paused: bool = False
    source_items: int = 0
    publisher_status: str = "OFFLINE"
    publisher_last_seen_at: str | None = None
    publisher_pending_jobs: int = 0
    publisher_uncertain_jobs: int = 0
    publisher_last_success_at: str | None = None
    publisher_last_failure_at: str | None = None
    automatic_publication: bool = False
