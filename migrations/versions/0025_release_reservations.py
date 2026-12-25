"""Add release_reservations table for frozen IST release slots and atomic claim fencing."""
import sqlalchemy as sa
from alembic import op

revision = "0025_release_reservations"
down_revision = "0024_evidence_and_cuts"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "release_reservations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("campaign_id", sa.String(36), sa.ForeignKey("campaigns.id"), nullable=True),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("publish_accounts.id"), nullable=False),
        sa.Column("expected_remote_account_id", sa.String(180), nullable=False),
        sa.Column("variant_id", sa.String(64), nullable=False),
        sa.Column("scheduled_at_utc", sa.String(40), nullable=False),
        sa.Column("display_timezone", sa.String(100), nullable=False, server_default="Asia/Kolkata"),
        sa.Column("local_date", sa.String(10), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="held"),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("approval_hash", sa.String(64), nullable=True),
        sa.Column("policy_revision", sa.Integer(), nullable=True),
        sa.Column("expires_at", sa.String(40), nullable=True),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_release_reservations_workspace_id", "release_reservations", ["workspace_id"])
    op.create_index("ix_release_reservations_account_date", "release_reservations", ["account_id", "local_date"])
    op.create_index("ix_release_reservations_variant_id", "release_reservations", ["variant_id"])


def downgrade():
    op.drop_index("ix_release_reservations_variant_id", table_name="release_reservations")
    op.drop_index("ix_release_reservations_account_date", table_name="release_reservations")
    op.drop_index("ix_release_reservations_workspace_id", table_name="release_reservations")
    op.drop_table("release_reservations")
