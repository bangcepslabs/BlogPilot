"""Store only the external identifier needed to resume a verified Tistory draft."""

import sqlalchemy as sa
from alembic import op

revision = "publisher_draft_identity_20261230"
down_revision = "auto_publish_ui_20261230"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("articles", sa.Column("publisher_draft_id", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("articles", "publisher_draft_id")
