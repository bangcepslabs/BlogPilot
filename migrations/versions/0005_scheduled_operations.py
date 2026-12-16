"""persist collection schedules and safe worker request budgets

Revision ID: 0005_scheduled_operations
Revises: 0004_legacy_posts
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_scheduled_operations"
down_revision = "0004_legacy_posts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scheduler_config",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("collection_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("collection_times", sa.JSON(), nullable=False),
        sa.Column("timezone", sa.String(length=40), nullable=False, server_default="Asia/Seoul"),
        sa.Column("ai_generation_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "scheduled_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("idempotency_key", sa.String(length=100), nullable=False),
        sa.Column("task_kind", sa.String(length=40), nullable=False),
        sa.Column("scheduled_for", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="RUNNING"),
        sa.Column("result_summary", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("error_message", sa.String(length=120), nullable=False, server_default=""),
        sa.UniqueConstraint("idempotency_key", name="uq_scheduled_runs_idempotency_key"),
    )
    op.create_index("ix_scheduled_runs_task_kind", "scheduled_runs", ["task_kind"])
    op.create_index("ix_scheduled_runs_scheduled_for", "scheduled_runs", ["scheduled_for"])
    op.create_table(
        "worker_heartbeat",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("state", sa.String(length=30), nullable=False, server_default="OFFLINE"),
        sa.Column("available", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("chatgpt_authenticated", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ai_paused", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "daily_ai_usage",
        sa.Column("usage_date", sa.String(length=10), primary_key=True),
        sa.Column("reserved_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "ai_request_reservations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("generation_job_id", sa.Integer(), sa.ForeignKey("generation_jobs.id"), nullable=False),
        sa.Column("source_item_id", sa.Integer(), sa.ForeignKey("source_items.id"), nullable=False),
        sa.Column("usage_date", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="RESERVED"),
        sa.Column("reserved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("generation_job_id", name="uq_ai_request_reservations_job"),
        sa.UniqueConstraint("source_item_id", name="uq_ai_request_reservations_source"),
    )
    op.create_index("ix_ai_request_reservations_usage_date", "ai_request_reservations", ["usage_date"])
    op.execute(
        sa.text(
            "INSERT INTO scheduler_config "
            "(id, collection_enabled, collection_times, timezone, ai_generation_enabled, updated_at) "
            "VALUES (1, 0, '[\"06:00\",\"18:00\"]', 'Asia/Seoul', 0, CURRENT_TIMESTAMP)"
        )
    )


def downgrade() -> None:
    op.drop_index("ix_ai_request_reservations_usage_date", table_name="ai_request_reservations")
    op.drop_table("ai_request_reservations")
    op.drop_table("daily_ai_usage")
    op.drop_table("worker_heartbeat")
    op.drop_index("ix_scheduled_runs_scheduled_for", table_name="scheduled_runs")
    op.drop_index("ix_scheduled_runs_task_kind", table_name="scheduled_runs")
    op.drop_table("scheduled_runs")
    op.drop_table("scheduler_config")
