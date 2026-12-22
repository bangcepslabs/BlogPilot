"""add opt-in, explicitly approved host worker queue

Revision ID: 0006_approved_worker_queue
Revises: 0005_scheduled_operations
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_approved_worker_queue"
down_revision = "0005_scheduled_operations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("generation_jobs") as batch:
        batch.add_column(
            sa.Column("approved_for_queue", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch.add_column(sa.Column("approved_for_queue_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("scheduler_config") as batch:
        batch.add_column(
            sa.Column("queue_worker_enabled", sa.Boolean(), nullable=False, server_default=sa.false())
        )
    with op.batch_alter_table("worker_heartbeat") as batch:
        batch.add_column(
            sa.Column("queue_state", sa.String(length=30), nullable=False, server_default="STOPPED")
        )


def downgrade() -> None:
    with op.batch_alter_table("worker_heartbeat") as batch:
        batch.drop_column("queue_state")
    with op.batch_alter_table("scheduler_config") as batch:
        batch.drop_column("queue_worker_enabled")
    with op.batch_alter_table("generation_jobs") as batch:
        batch.drop_column("approved_for_queue_at")
        batch.drop_column("approved_for_queue")
