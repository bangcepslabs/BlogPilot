from pydantic import BaseModel, Field, field_validator


class ArticleUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=250)
    body_markdown: str | None = Field(default=None, max_length=30000)
    seo_description: str | None = Field(default=None, max_length=320)
    category: str | None = Field(default=None, max_length=100)
    tags: list[str] | None = Field(default=None, min_length=5, max_length=10)
    official_sources: list[str] | None = Field(default=None, max_length=30)

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, value):
        if value is None: return value
        cleaned = list(dict.fromkeys(tag.strip() for tag in value if tag.strip()))
        if not 5 <= len(cleaned) <= 10:
            raise ValueError("tags must contain 5 to 10 non-empty unique values")
        return cleaned


class ArticlePreviewRequest(BaseModel):
    title: str = Field(min_length=1, max_length=250)
    body_markdown: str = Field(max_length=30_000)
    seo_description: str = Field(max_length=320)
    official_sources: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("official_sources")
    @classmethod
    def bound_preview_sources(cls, values: list[str]) -> list[str]:
        if any(len(value) > 4_000 for value in values):
            raise ValueError("source entries must be at most 4000 characters")
        return values
