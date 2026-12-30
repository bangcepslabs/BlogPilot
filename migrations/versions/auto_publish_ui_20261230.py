"""Persist opt-in browser publication controls with safe defaults."""

import sqlalchemy as sa
from alembic import op

revision = "auto_publish_ui_20261230"
down_revision = "final_auto_settings_20261229"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scheduler_config",
        sa.Column(
            "automatic_publication_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "scheduler_config",
        sa.Column("publication_mode", sa.String(24), nullable=False, server_default="MANUAL"),
    )
    op.add_column(
        "scheduler_config",
        sa.Column(
            "publication_times",
            sa.JSON(),
            nullable=False,
            server_default='["10:00"]',
        ),
    )


def downgrade() -> None:
    op.drop_column("scheduler_config", "publication_times")
    op.drop_column("scheduler_config", "publication_mode")
    op.drop_column("scheduler_config", "automatic_publication_enabled")
