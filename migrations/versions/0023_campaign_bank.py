"""Add campaign bank, immutable idea revisions, and job-to-revision link tables."""
import sqlalchemy as sa
from alembic import op

revision = "0023_campaign_bank"
down_revision = "0022_multi_account_and_schedules"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "campaigns",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("campaign_key", sa.String(80), nullable=False),
        sa.Column("name", sa.String(180), nullable=False),
        sa.Column("audience", sa.Text(), nullable=False),
        sa.Column("language", sa.String(30), nullable=False, server_default="en"),
        sa.Column("region", sa.String(8), nullable=False, server_default="IN"),
        sa.Column("timezone", sa.String(100), nullable=False, server_default="Asia/Kolkata"),
        sa.Column("brand_name", sa.String(120), nullable=False),
        sa.Column("brand_asset_id", sa.String(36), nullable=True),
        sa.Column("logo_requirement", sa.Text(), nullable=False, server_default=""),
        sa.Column("approver_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reply_owner_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reply_backup_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("allowed_account_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("pillars", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("source_hash", sa.String(64), nullable=True),
        sa.Column("policy_revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("settings", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("workspace_id", "campaign_key", name="uq_campaigns_workspace_key"),
    )
    op.create_index("ix_campaigns_workspace_id", "campaigns", ["workspace_id"])

    op.create_table(
        "campaign_ideas",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("campaign_id", sa.String(36), sa.ForeignKey("campaigns.id"), nullable=False),
        sa.Column("bank_id", sa.String(16), nullable=False),
        sa.Column("pillar", sa.Integer(), nullable=False),
        sa.Column("format", sa.String(16), nullable=False),
        sa.Column("source_page", sa.Integer(), nullable=False),
        sa.Column("source_mode", sa.String(24), nullable=False),
        sa.Column("current_revision_id", sa.String(36), nullable=True),
        sa.Column("current_revision_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("evidence_status", sa.String(32), nullable=False, server_default="not_required"),
        sa.Column("local_edited", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("workspace_id", "campaign_id", "bank_id", name="uq_campaign_ideas_ws_camp_bank"),
    )
    op.create_index("ix_campaign_ideas_campaign_id", "campaign_ideas", ["campaign_id"])
    op.create_index("ix_campaign_ideas_workspace_id", "campaign_ideas", ["workspace_id"])

    op.create_table(
        "campaign_idea_revisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("campaign_id", sa.String(36), sa.ForeignKey("campaigns.id"), nullable=False),
        sa.Column("idea_id", sa.String(36), sa.ForeignKey("campaign_ideas.id"), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("origin", sa.String(24), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("idea_id", "revision_number", name="uq_idea_revisions_idea_seq"),
    )
    op.create_index("ix_campaign_idea_revisions_idea_id", "campaign_idea_revisions", ["idea_id"])
    op.create_index("ix_campaign_idea_revisions_workspace_id", "campaign_idea_revisions", ["workspace_id"])

    op.create_table(
        "job_idea_links",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=False, unique=True),
        sa.Column("campaign_id", sa.String(36), sa.ForeignKey("campaigns.id"), nullable=False),
        sa.Column("idea_id", sa.String(36), sa.ForeignKey("campaign_ideas.id"), nullable=False),
        sa.Column("idea_revision_id", sa.String(36), sa.ForeignKey("campaign_idea_revisions.id"), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_job_idea_links_workspace_id", "job_idea_links", ["workspace_id"])
    op.create_index("ix_job_idea_links_campaign_id", "job_idea_links", ["campaign_id"])
    op.create_index("ix_job_idea_links_idea_revision_id", "job_idea_links", ["idea_revision_id"])


def downgrade():
    op.drop_index("ix_job_idea_links_idea_revision_id", table_name="job_idea_links")
    op.drop_index("ix_job_idea_links_campaign_id", table_name="job_idea_links")
    op.drop_index("ix_job_idea_links_workspace_id", table_name="job_idea_links")
    op.drop_table("job_idea_links")
    op.drop_index("ix_campaign_idea_revisions_workspace_id", table_name="campaign_idea_revisions")
    op.drop_index("ix_campaign_idea_revisions_idea_id", table_name="campaign_idea_revisions")
    op.drop_table("campaign_idea_revisions")
    op.drop_index("ix_campaign_ideas_workspace_id", table_name="campaign_ideas")
    op.drop_index("ix_campaign_ideas_campaign_id", table_name="campaign_ideas")
    op.drop_table("campaign_ideas")
    op.drop_index("ix_campaigns_workspace_id", table_name="campaigns")
    op.drop_table("campaigns")
