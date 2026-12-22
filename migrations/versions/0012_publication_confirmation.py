"""record verified public title and time"""

import sqlalchemy as sa
from alembic import op

revision = "0012_publication_confirmation"
down_revision = "0011_publisher_pipeline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("articles", sa.Column("published_title", sa.String(500), nullable=True))
    op.add_column("articles", sa.Column("publication_confirmed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("articles", "publication_confirmed_at")
    op.drop_column("articles", "published_title")
