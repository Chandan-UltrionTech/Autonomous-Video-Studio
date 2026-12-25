"""Add evidence_spans and cut_sources tables for authentic demos and independent vertical cuts."""
import sqlalchemy as sa
from alembic import op

revision = "0024_evidence_and_cuts"
down_revision = "0023_campaign_bank"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "evidence_spans",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("idea_id", sa.String(36), sa.ForeignKey("campaign_ideas.id"), nullable=True),
        sa.Column("source_artifact_id", sa.String(36), nullable=True),
        sa.Column("source_sha256", sa.String(64), nullable=False),
        sa.Column("source_duration_ms", sa.Integer(), nullable=False),
        sa.Column("in_ms", sa.Integer(), nullable=False),
        sa.Column("out_ms", sa.Integer(), nullable=False),
        sa.Column("feature_name", sa.String(120), nullable=False),
        sa.Column("claim", sa.Text(), nullable=False),
        sa.Column("event_tags", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("dataset_kind", sa.String(24), nullable=False, server_default="fictional"),
        sa.Column("permission_ref", sa.String(180), nullable=True),
        sa.Column("clearance_status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("cleared_by", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("expires_at", sa.String(40), nullable=True),
        sa.Column("superseded_by_id", sa.String(36), nullable=True),
        sa.Column("transforms", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_evidence_spans_workspace_id", "evidence_spans", ["workspace_id"])
    op.create_index("ix_evidence_spans_idea_id", "evidence_spans", ["idea_id"])
    op.create_index("ix_evidence_spans_source_sha256", "evidence_spans", ["source_sha256"])

    op.create_table(
        "cut_sources",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("child_version_id", sa.String(36), nullable=False, unique=True),
        sa.Column("parent_version_id", sa.String(36), nullable=False),
        sa.Column("parent_sha256", sa.String(64), nullable=False),
        sa.Column("source_ranges", sa.JSON(), nullable=False),
        sa.Column("crop_spec", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("caption_decisions", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("narration_decisions", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("cta_text", sa.Text(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("needs_fresh_review", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_cut_sources_workspace_id", "cut_sources", ["workspace_id"])
    op.create_index("ix_cut_sources_parent_version_id", "cut_sources", ["parent_version_id"])


def downgrade():
    op.drop_index("ix_cut_sources_parent_version_id", table_name="cut_sources")
    op.drop_index("ix_cut_sources_workspace_id", table_name="cut_sources")
    op.drop_table("cut_sources")
    op.drop_index("ix_evidence_spans_source_sha256", table_name="evidence_spans")
    op.drop_index("ix_evidence_spans_idea_id", table_name="evidence_spans")
    op.drop_index("ix_evidence_spans_workspace_id", "evidence_spans")
    op.drop_table("evidence_spans")
