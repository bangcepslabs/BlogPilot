"""add explicitly gated scheduled generation settings"""

import sqlalchemy as sa
from alembic import op

revision = "0010_scheduled_generation"
down_revision = "0009_tistory_publisher_watch"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("scheduled_runs") as batch_op:
        batch_op.add_column(
            sa.Column(
                "source_item_id",
                sa.Integer(),
                sa.ForeignKey("source_items.id", name="fk_scheduled_runs_source_item_id_source_items"),
                nullable=True,
            )
        )
    op.add_column(
        "scheduler_config",
        sa.Column("ai_generation_times", sa.JSON(), nullable=False, server_default='["09:00"]'),
    )
    op.add_column(
        "scheduler_config",
        sa.Column("ai_generation_support_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("scheduler_config", "ai_generation_support_confirmed")
    op.drop_column("scheduler_config", "ai_generation_times")
    with op.batch_alter_table("scheduled_runs") as batch_op:
        batch_op.drop_column("source_item_id")
