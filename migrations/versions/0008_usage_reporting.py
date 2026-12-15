"""Index workspace and project usage ledger access paths."""

from alembic import op

revision = "0008_usage_reporting"
down_revision = "0007_voice_audio_platform"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_usage_workspace_created", "usage", ["workspace_id", "created_at", "id"])
    op.create_index("ix_usage_job_created", "usage", ["job_id", "created_at", "id"])


def downgrade():
    op.drop_index("ix_usage_job_created", table_name="usage")
    op.drop_index("ix_usage_workspace_created", table_name="usage")
