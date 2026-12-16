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
