import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class SchedulerUpdate(BaseModel):
    collection_enabled: bool
    collection_times: list[str] = Field(min_length=1, max_length=4)
    ai_generation_enabled: bool = False

    @field_validator("collection_times")
    @classmethod
    def valid_times(cls, values: list[str]) -> list[str]:
        for value in values:
            if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
                raise ValueError("Times must use 24-hour HH:MM notation")
        if len(set(values)) != len(values):
            raise ValueError("Collection times must be unique")
        return sorted(values)


class WorkerControlUpdate(BaseModel):
    queue_worker_enabled: bool

class WorkerStatusUpdate(BaseModel):
    available: bool
    chatgpt_authenticated: bool
    error_code: Literal["none", "cli_unavailable", "authentication", "runtime"] = "none"
    queue_state: Literal["STOPPED", "IDLE", "PAUSED", "WORKING", "AUTH_REQUIRED", "LIMIT_REACHED"] | None = None
