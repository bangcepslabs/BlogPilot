"""persist deduplicated operational events"""

import sqlalchemy as sa
from alembic import op

revision = "0013_operational_events"
down_revision = "0012_publication_confirmation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "operational_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_key", sa.String(160), nullable=False, unique=True),
        sa.Column("kind", sa.String(60), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False, server_default="WARNING"),
        sa.Column("related_job_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="OPEN"),
        sa.Column("details", sa.String(1000), nullable=False, server_default=""),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_operational_events_event_key", "operational_events", ["event_key"], unique=True)
    op.create_index("ix_operational_events_kind", "operational_events", ["kind"])
    op.create_index("ix_operational_events_status", "operational_events", ["status"])


def downgrade() -> None:
    op.drop_table("operational_events")
