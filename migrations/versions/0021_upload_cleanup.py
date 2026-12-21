"""Durable provider input cleanup intents."""
import sqlalchemy as sa
from alembic import op

revision = "0021_upload_cleanup"
down_revision = "0020_cp2_foundations"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "upload_cleanup",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("provider", sa.String(36), nullable=False),
        sa.Column("connection_id", sa.String(128)),
        sa.Column("credential_hash", sa.String(64), nullable=False),
        sa.Column("marker", sa.String(100), unique=True, nullable=False),
        sa.Column("media_hash", sa.String(64), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("mime", sa.String(128), nullable=False),
        sa.Column("resource", sa.String(160)),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("claim", sa.String(36)),
        sa.Column("cursor", sa.Text()),
        sa.Column("due_at", sa.String(40), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_upload_cleanup_due", "upload_cleanup", ["state", "due_at"])


def downgrade():
    op.drop_table("upload_cleanup")
