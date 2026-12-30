import re
from typing import Literal

from pydantic import BaseModel, Field, StrictBool, field_validator, model_validator


class SchedulerUpdate(BaseModel):
    collection_enabled: bool
    collection_times: list[str] = Field(min_length=1, max_length=4)
    ai_generation_enabled: bool = False
    ai_generation_times: list[str] = Field(default_factory=lambda: ["09:00"], max_length=4)
    ai_generation_support_confirmed: bool = False
    minimum_recommendation_score: int | None = Field(default=None, ge=0, le=100)
    source_max_age_hours: int | None = Field(default=None, ge=72, le=720)
    daily_generation_limit: int | None = Field(default=None, ge=0, le=2)
    daily_scheduled_generation_limit: int | None = Field(default=None, ge=0, le=1)
    daily_publication_limit: int | None = Field(default=None, ge=0, le=1)
    automatic_publication_enabled: bool = False
    publication_mode: Literal["MANUAL", "AUTO_DRAFT", "AUTO_PRIVATE", "AUTO_PUBLIC"] = "MANUAL"
    publication_times: list[str] = Field(default_factory=lambda: ["10:00"], max_length=4)

    @field_validator("collection_times")
    @classmethod
    def valid_times(cls, values: list[str]) -> list[str]:
        for value in values:
            if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
                raise ValueError("Times must use 24-hour HH:MM notation")
        if len(set(values)) != len(values):
            raise ValueError("Times must be unique")
        return sorted(values)

    @field_validator("ai_generation_times")
    @classmethod
    def valid_ai_times(cls, values: list[str]) -> list[str]:
        return cls.valid_times(values) if values else values

    @field_validator("publication_times")
    @classmethod
    def valid_publication_times(cls, values: list[str]) -> list[str]:
        return cls.valid_times(values) if values else values

    @model_validator(mode="after")
    def enabled_ai_requires_time(self):
        if self.ai_generation_enabled and not self.ai_generation_times:
            raise ValueError("At least one generation time is required when scheduled generation is enabled")
        if self.automatic_publication_enabled and self.publication_mode == "MANUAL":
            raise ValueError("Automatic publication requires a non-manual publication mode")
        if self.automatic_publication_enabled and not self.publication_times:
            raise ValueError("At least one publication time is required when automatic publication is enabled")
        if (
            self.daily_scheduled_generation_limit is not None
            and self.daily_generation_limit is not None
            and self.daily_scheduled_generation_limit > self.daily_generation_limit
        ):
            raise ValueError("Scheduled generation limit cannot exceed total daily generation limit")
        return self


class PipelineControlUpdate(BaseModel):
    publisher_auto_queue_enabled: StrictBool | None = None
    automation_paused: StrictBool | None = None
    automatic_approval_enabled: StrictBool | None = None
    discord_notifications_enabled: StrictBool | None = None

    @model_validator(mode="after")
    def require_control(self):
        if not self.model_fields_set:
            raise ValueError("At least one automation control is required")
        return self


class ReleaseApprovalRequest(BaseModel):
    tag: str = Field(min_length=5, max_length=32, pattern=r"^v[0-9]+\.[0-9]+\.[0-9]+$")
    sha: str = Field(pattern=r"^[0-9a-f]{40}$")

class WorkerControlUpdate(BaseModel):
    queue_worker_enabled: bool

class WorkerStatusUpdate(BaseModel):
    available: bool
    chatgpt_authenticated: bool
    error_code: Literal["none", "cli_unavailable", "authentication", "runtime"] = "none"
    queue_state: Literal["STOPPED", "IDLE", "PAUSED", "WORKING", "AUTH_REQUIRED", "LIMIT_REACHED"] | None = None
