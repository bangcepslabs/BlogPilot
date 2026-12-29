"""Persist full-automation controls without changing existing defaults."""

import sqlalchemy as sa
from alembic import op

revision = "final_automation_settings_20261229"
down_revision = "0013_operational_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scheduler_config",
        sa.Column("automatic_approval_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "scheduler_config",
        sa.Column("automatic_approval_initialized", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "scheduler_config",
        sa.Column("minimum_recommendation_score", sa.Integer(), nullable=False, server_default="65"),
    )
    op.add_column(
        "scheduler_config",
        sa.Column("source_max_age_hours", sa.Integer(), nullable=False, server_default="168"),
    )
    op.add_column(
        "scheduler_config",
        sa.Column("daily_generation_limit", sa.Integer(), nullable=False, server_default="2"),
    )
    op.add_column(
        "scheduler_config",
        sa.Column("daily_scheduled_generation_limit", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "scheduler_config",
        sa.Column("daily_publication_limit", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "scheduler_config",
        sa.Column("discord_notifications_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("scheduler_config", "discord_notifications_enabled")
    op.drop_column("scheduler_config", "daily_publication_limit")
    op.drop_column("scheduler_config", "daily_scheduled_generation_limit")
    op.drop_column("scheduler_config", "daily_generation_limit")
    op.drop_column("scheduler_config", "source_max_age_hours")
    op.drop_column("scheduler_config", "minimum_recommendation_score")
    op.drop_column("scheduler_config", "automatic_approval_initialized")
    op.drop_column("scheduler_config", "automatic_approval_enabled")
