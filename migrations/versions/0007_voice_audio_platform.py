"""Add speech metadata to stage artifacts and custom voice lifecycle table."""

import sqlalchemy as sa
from alembic import op

revision = "0007_voice_audio_platform"
down_revision = "0006_reference_media"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("stage_artifacts", sa.Column("provider_id", sa.String(40), nullable=True))
    op.add_column("stage_artifacts", sa.Column("model_id", sa.String(160), nullable=True))
    op.add_column("stage_artifacts", sa.Column("voice_id", sa.String(200), nullable=True))
    op.add_column("stage_artifacts", sa.Column("speaker_id", sa.String(80), nullable=True))
    op.add_column("stage_artifacts", sa.Column("duration_seconds", sa.Float(), nullable=True))
    op.add_column("stage_artifacts", sa.Column("sample_rate", sa.Integer(), nullable=True))
    op.add_column("stage_artifacts", sa.Column("channels", sa.Integer(), nullable=True))
    op.add_column("stage_artifacts", sa.Column("codec", sa.String(40), nullable=True))
    op.add_column(
        "stage_artifacts",
        sa.Column("details", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
    )
    op.create_table(
        "custom_voices",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("provider_id", sa.String(40), nullable=False),
        sa.Column("provider_voice_id", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("owner_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("allowed_project_ids", sa.JSON(), nullable=False),
        sa.Column("consent_status", sa.String(40), nullable=False),
        sa.Column("consent_reference", sa.String(240), nullable=True),
        sa.Column("consent_recorded_at", sa.String(40), nullable=True),
        sa.Column("rights_declaration", sa.Text(), nullable=True),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("error_message", sa.String(500), nullable=True),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.Column("revoked_at", sa.String(40), nullable=True),
    )
    op.create_index("ix_custom_voices_workspace_id", "custom_voices", ["workspace_id"])
    op.create_index("ix_custom_voices_status", "custom_voices", ["status"])


def downgrade() -> None:
    op.drop_index("ix_custom_voices_status", table_name="custom_voices")
    op.drop_index("ix_custom_voices_workspace_id", table_name="custom_voices")
    op.drop_table("custom_voices")
    op.drop_column("stage_artifacts", "details")
    op.drop_column("stage_artifacts", "codec")
    op.drop_column("stage_artifacts", "channels")
    op.drop_column("stage_artifacts", "sample_rate")
    op.drop_column("stage_artifacts", "duration_seconds")
    op.drop_column("stage_artifacts", "speaker_id")
    op.drop_column("stage_artifacts", "voice_id")
    op.drop_column("stage_artifacts", "model_id")
    op.drop_column("stage_artifacts", "provider_id")
