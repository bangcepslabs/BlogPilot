"""persist human fact-check and Tistory publication history

Revision ID: 0007_tistory_publisher
Revises: 0006_approved_worker_queue
"""

import sqlalchemy as sa
from alembic import op

revision = "0007_tistory_publisher"
down_revision = "0006_approved_worker_queue"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("articles") as batch:
        batch.add_column(sa.Column("publication_url", sa.String(length=2000), nullable=True))
        batch.add_column(sa.Column("fact_checked_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("publication_logs") as batch:
        batch.add_column(
            sa.Column(
                "created_at", sa.DateTime(timezone=True), nullable=False,
                server_default=sa.func.current_timestamp(),
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("publication_logs") as batch:
        batch.drop_column("created_at")
    with op.batch_alter_table("articles") as batch:
        batch.drop_column("fact_checked_at")
        batch.drop_column("publication_url")
