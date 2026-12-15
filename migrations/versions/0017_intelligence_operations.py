"""Add the standalone intelligence worker queue."""

import sqlalchemy as sa
from alembic import op

revision = "0017_intelligence_operations"
down_revision = "0016_ux_redesign_foundations"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "intelligence_operations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("requested_by", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("operation_type", sa.String(40), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=True),
        sa.Column("error", sa.JSON(), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("lease_token", sa.String(36), nullable=True),
        sa.Column("next_at", sa.String(40), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("workspace_id", "requested_by", "idempotency_key"),
    )
    op.create_index("ix_intelligence_queue", "intelligence_operations", ["status", "next_at", "created_at"])


def downgrade():
    op.drop_table("intelligence_operations")
