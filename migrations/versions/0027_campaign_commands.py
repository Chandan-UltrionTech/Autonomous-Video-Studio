"""Replay campaign commands transactionally, scoped by workspace and actor."""
import sqlalchemy as sa
from alembic import op

revision = "0027_campaign_commands"
down_revision = "0026_campaign_outcomes"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "campaign_commands",
        sa.Column("key_hash", sa.String(64), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_campaign_commands_workspace_id", "campaign_commands", ["workspace_id"])


def downgrade():
    op.drop_table("campaign_commands")
