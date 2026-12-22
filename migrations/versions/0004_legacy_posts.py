"""add imported legacy posts for duplicate detection

Revision ID: 0004_legacy_posts
Revises: 0003_admin_review
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_legacy_posts"
down_revision = "0003_admin_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "legacy_posts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("url", sa.String(length=2000), nullable=False),
        sa.Column("normalized_title", sa.String(length=500), nullable=False),
        sa.Column("normalized_url", sa.String(length=2000), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("normalized_url", name="uq_legacy_posts_normalized_url"),
    )
    op.create_index("ix_legacy_posts_normalized_title", "legacy_posts", ["normalized_title"])


def downgrade() -> None:
    op.drop_index("ix_legacy_posts_normalized_title", table_name="legacy_posts")
    op.drop_table("legacy_posts")
