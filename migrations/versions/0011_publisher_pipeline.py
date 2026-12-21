"""default-off publisher pipeline controls"""

import sqlalchemy as sa
from alembic import op

revision = "0011_publisher_pipeline"
down_revision = "0010_scheduled_generation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("scheduler_config", sa.Column(
        "publisher_auto_queue_enabled", sa.Boolean(), nullable=False, server_default=sa.false()
    ))
    op.add_column("scheduler_config", sa.Column(
        "automation_paused", sa.Boolean(), nullable=False, server_default=sa.false()
    ))


def downgrade() -> None:
    op.drop_column("scheduler_config", "automation_paused")
    op.drop_column("scheduler_config", "publisher_auto_queue_enabled")
