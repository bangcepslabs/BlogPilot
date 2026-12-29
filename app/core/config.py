from functools import lru_cache

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
    app_env: str = "development"
    app_port: int = Field(default=8091, ge=1, le=65535)
    tz: str = "Asia/Seoul"
    database_url: str = "sqlite:///./data/blogpilot.db"
    ai_provider: str = "disabled"
    ai_external_requests_enabled: bool = False
    allow_paid_api: bool = False
    allow_api_fallback: bool = False
    allow_auto_credit_purchase: bool = False
    max_posts_per_day: int = Field(default=2, ge=0)
    stop_on_rate_limit: bool = True
    auto_approval_enabled: bool = False
    discord_webhook_url: str = ""
    homepilot_status_token: str = ""
    auto_publish: bool = False
    image_generation: bool = False
    admin_password_hash: str = ""
    app_session_secret: str = ""
    worker_token: str = ""
    session_max_age_seconds: int = Field(default=1800, ge=300, le=86400)

    @field_validator("ai_provider")
    @classmethod
    def known_provider(cls, value: str) -> str:
        if value not in {"disabled", "mock"}:
            raise ValueError("Only disabled or mock AI providers are available in Phase 1")
        return value

    @model_validator(mode="after")
    def mock_provider_is_test_only(self):
        if self.ai_provider == "mock" and self.app_env != "test":
            raise ValueError("The mock AI provider is available only in the test environment")
        return self

    @field_validator(
        "ai_external_requests_enabled",
        "allow_paid_api",
        "allow_api_fallback",
        "allow_auto_credit_purchase",
        "auto_publish",
        "image_generation",
    )
    @classmethod
    def unsafe_flags_off(cls, value: bool) -> bool:
        if value:
            raise ValueError(
                "External AI, paid API, fallback, auto purchase, image generation and publishing are disabled"
            )
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
