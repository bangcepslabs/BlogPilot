from pydantic import BaseModel


class SystemStatus(BaseModel):
    version: str
    service: str
    database: str
    ai_provider: str
    scheduler_enabled: bool
    auto_publish: bool
    external_ai_enabled: bool
