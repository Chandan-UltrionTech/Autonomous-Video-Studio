"""Persist narration checkpoints and per-user notification reads."""

import sqlalchemy as sa
from alembic import op

revision = "0003_stage_outputs"
down_revision = "0002_immutable_media"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stage_artifacts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("attempt_ref", sa.String(120), nullable=False),
        sa.Column("scene_id", sa.String(80), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("job_id", "attempt_ref", "scene_id"),
    )
    op.create_index("ix_stage_artifacts_job_id", "stage_artifacts", ["job_id"])
    op.create_table(
        "notification_reads",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("event_id", sa.Integer(), sa.ForeignKey("job_events.id"), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("notification_reads")
    op.drop_table("stage_artifacts")
