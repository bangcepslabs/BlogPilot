from datetime import datetime

from pydantic import BaseModel, Field, HttpUrl, field_validator


class ManualSourceCreate(BaseModel):
    source_name: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=3, max_length=500)
    url: HttpUrl
    published_at: datetime | None = None
    summary: str = Field(default="", max_length=10_000)
    category: str = Field(min_length=1, max_length=100)


class GenerationJobCreate(BaseModel):
    source_item_id: int = Field(gt=0)


class GenerationJobComplete(BaseModel):
    output: str = Field(min_length=2, max_length=50_000)


class ManualArticleCreate(BaseModel):
    title: str = Field(min_length=8, max_length=250)
    seo_description: str = Field(min_length=30, max_length=320)
    category: str = Field(min_length=1, max_length=100)
    tags: list[str] = Field(min_length=5, max_length=10)
    body_markdown: str = Field(min_length=100, max_length=30_000)
    official_sources: list[str] = Field(min_length=1, max_length=10)

    @field_validator("tags")
    @classmethod
    def clean_manual_tags(cls, tags: list[str]) -> list[str]:
        cleaned = list(dict.fromkeys(tag.strip() for tag in tags if tag.strip()))
        if not 5 <= len(cleaned) <= 10:
            raise ValueError("tags must contain 5 to 10 unique values")
        return cleaned


class SourceItemResponse(BaseModel):
    id: int
    source_name: str
    title: str
    url: str
    published_at: datetime | None
    collected_at: datetime
    summary: str
    category: str
    recent_72h: bool
    recommendation_score: int
    score_breakdown: dict[str, int]
    recommendation_reasons: list[str]
    duplicate_blocked: bool
    duplicate_reasons: list[str]
    potential_duplicate: bool
    similar_title: str
    similarity: float | None
    generation_status: str


class LegacyPostCreate(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    url: HttpUrl


class LegacyCsvImport(BaseModel):
    csv_text: str = Field(max_length=1_000_000)


class ArticleResponse(BaseModel):
    id: int
    title: str
    meta_description: str
    category: str
    tags: list[str]
    status: str
    validation_status: str
    generated_at: datetime | None


class GenerationJobResponse(BaseModel):
    id: int
    status: str
    created_at: datetime
    source_item_id: int | None
    error_message: str
