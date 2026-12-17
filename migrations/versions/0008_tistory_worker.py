"""track the isolated Tistory publisher worker's last reported state

Revision ID: 0008_tistory_worker
Revises: 0007_tistory_publisher
"""

import sqlalchemy as sa
from alembic import op

revision = "0008_tistory_worker"
down_revision = "0007_tistory_publisher"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tistory_publisher_heartbeat",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("state", sa.String(length=30), nullable=False, server_default="OFFLINE"),
        sa.Column("headless", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.current_timestamp()),
    )


def downgrade() -> None:
    op.drop_table("tistory_publisher_heartbeat")
