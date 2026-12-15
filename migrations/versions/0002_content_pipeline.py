"""Add feed ingestion and human-reviewed draft fields."""

import sqlalchemy as sa
from alembic import op

revision = "0002_content_pipeline"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "feed_sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False, unique=True),
        sa.Column("url", sa.String(500), nullable=False, unique=True),
        sa.Column("category", sa.String(100), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(500), nullable=False, server_default=""),
    )
    op.create_table(
        "source_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_name", sa.String(120), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("url", sa.String(2000), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("category", sa.String(100), nullable=False, server_default=""),
        sa.UniqueConstraint("url", name="uq_source_items_url"),
    )
    op.create_index("ix_source_items_source_name", "source_items", ["source_name"])
    with op.batch_alter_table("articles") as batch:
        batch.add_column(sa.Column("meta_description", sa.String(320), nullable=False, server_default=""))
        batch.add_column(sa.Column("category", sa.String(100), nullable=False, server_default=""))
        batch.add_column(sa.Column("tags", sa.JSON(), nullable=False, server_default="[]"))
        batch.add_column(sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(
            sa.Column("validation_status", sa.String(40), nullable=False, server_default="PENDING")
        )
    with op.batch_alter_table("generation_jobs") as batch:
        batch.add_column(sa.Column("source_item_id", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("prompt", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("evidence_snapshot", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("output", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("error_message", sa.Text(), nullable=False, server_default=""))
        batch.create_foreign_key("fk_generation_jobs_source_item", "source_items", ["source_item_id"], ["id"])


def downgrade():
    with op.batch_alter_table("generation_jobs") as batch:
        batch.drop_constraint("fk_generation_jobs_source_item", type_="foreignkey")
        batch.drop_column("error_message")
        batch.drop_column("output")
        batch.drop_column("evidence_snapshot")
        batch.drop_column("prompt")
        batch.drop_column("source_item_id")
    with op.batch_alter_table("articles") as batch:
        batch.drop_column("validation_status")
        batch.drop_column("generated_at")
        batch.drop_column("tags")
        batch.drop_column("category")
        batch.drop_column("meta_description")
    op.drop_index("ix_source_items_source_name", table_name="source_items")
    op.drop_table("source_items")
    op.drop_table("feed_sources")
