"""persist explicit publisher pause control"""

import sqlalchemy as sa
from alembic import op

revision = "0009_tistory_publisher_watch"
down_revision = "0008_tistory_worker"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tistory_publisher_heartbeat",
        sa.Column("paused", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("tistory_publisher_heartbeat", "paused")
