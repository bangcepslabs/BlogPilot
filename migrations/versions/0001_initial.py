"""Initial BlogPilot schema."""

import sqlalchemy as sa
from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "topics",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False, unique=True),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
    )
    op.create_table(
        "articles",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(250), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "DRAFT",
                "VALIDATING",
                "REVIEW_PENDING",
                "APPROVED",
                "REJECTED",
                "PUBLISHED",
                "FAILED",
                name="articlestatus",
            ),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_articles_status", "articles", ["status"])
    for table, cols in {
        "article_sources": [
            sa.Column("article_id", sa.Integer(), sa.ForeignKey("articles.id"), nullable=False),
            sa.Column("citation", sa.Text(), nullable=False),
        ],
        "generation_jobs": [
            sa.Column("status", sa.String(40), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        ],
        "validation_results": [
            sa.Column("article_id", sa.Integer(), sa.ForeignKey("articles.id"), nullable=False),
            sa.Column("result", sa.String(40), nullable=False),
            sa.Column("details", sa.Text(), nullable=False),
        ],
        "publication_logs": [
            sa.Column("article_id", sa.Integer(), sa.ForeignKey("articles.id"), nullable=False),
            sa.Column("outcome", sa.String(40), nullable=False),
            sa.Column("details", sa.Text(), nullable=False),
        ],
        "audit_logs": [
            sa.Column("action", sa.String(100), nullable=False),
            sa.Column("entity", sa.String(100), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        ],
    }.items():
        op.create_table(table, sa.Column("id", sa.Integer(), primary_key=True), *cols)


def downgrade():
    for table in [
        "audit_logs",
        "publication_logs",
        "validation_results",
        "generation_jobs",
        "article_sources",
    ]:
        op.drop_table(table)
    op.drop_index("ix_articles_status", table_name="articles")
    op.drop_table("articles")
    op.drop_table("topics")
