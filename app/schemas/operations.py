import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class SchedulerUpdate(BaseModel):
    collection_enabled: bool
    collection_times: list[str] = Field(min_length=1, max_length=4)
    ai_generation_enabled: bool = False
    ai_generation_times: list[str] = Field(default_factory=lambda: ["09:00"], max_length=4)
    ai_generation_support_confirmed: bool = False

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

    @model_validator(mode="after")
    def enabled_ai_requires_time(self):
        if self.ai_generation_enabled and not self.ai_generation_times:
            raise ValueError("At least one generation time is required when scheduled generation is enabled")
        return self


class WorkerControlUpdate(BaseModel):
    queue_worker_enabled: bool

class WorkerStatusUpdate(BaseModel):
    available: bool
    chatgpt_authenticated: bool
    error_code: Literal["none", "cli_unavailable", "authentication", "runtime"] = "none"
    queue_state: Literal["STOPPED", "IDLE", "PAUSED", "WORKING", "AUTH_REQUIRED", "LIMIT_REACHED"] | None = None
