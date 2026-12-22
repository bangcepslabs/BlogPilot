import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.article import Article
from app.models.records import ArticleRevision, ArticleSource, AuditLog


def record_article_history(db: Session, article: Article, action: str) -> None:
    db.flush()
    sources = list(db.scalars(select(ArticleSource).where(ArticleSource.article_id == article.id)))
    snapshot = json.dumps(
        {
            "title": article.title,
            "body": article.body,
            "meta_description": article.meta_description,
            "category": article.category,
            "tags": article.tags,
            "status": article.status.value,
            "publication_status": article.publication_status,
            "publication_url": article.publication_url,
            "fact_checked_at": article.fact_checked_at.isoformat() if article.fact_checked_at else None,
            "sources": [source.citation for source in sources],
        },
        ensure_ascii=False,
    )
    db.add(ArticleRevision(article_id=article.id, action=action, snapshot=snapshot))
    db.add(AuditLog(action=action, entity="article", entity_id=article.id))
