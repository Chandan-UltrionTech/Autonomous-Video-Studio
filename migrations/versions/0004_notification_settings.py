"""Add personal milestone preferences and dismissed state."""

import sqlalchemy as sa
from alembic import op

revision = "0004_notification_settings"
down_revision = "0003_stage_outputs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("notification_preferences", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
    op.add_column("notification_reads", sa.Column("dismissed", sa.Boolean(), nullable=False, server_default=sa.text("false")))


def downgrade() -> None:
    op.drop_column("notification_reads", "dismissed")
    op.drop_column("users", "notification_preferences")
