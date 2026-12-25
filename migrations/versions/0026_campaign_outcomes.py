"""Add campaign_enquiries, campaign_creative_releases, campaign_metric_snapshots, and campaign_incidents tables."""
import sqlalchemy as sa
from alembic import op

revision = "0026_campaign_outcomes"
down_revision = "0025_release_reservations"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "campaign_creative_releases",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("campaign_id", sa.String(36), sa.ForeignKey("campaigns.id"), nullable=False),
        sa.Column("creative_key", sa.String(80), nullable=False),
        sa.Column("bank_id", sa.String(16), nullable=True),
        sa.Column("pillar", sa.Integer(), nullable=True),
        sa.Column("is_cut", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("parent_creative_key", sa.String(80), nullable=True),
        sa.Column("platform_receipts", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("released_at_utc", sa.String(40), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("workspace_id", "campaign_id", "creative_key", name="uq_creative_release_ws_camp_key"),
    )
    op.create_index("ix_campaign_creative_releases_workspace_id", "campaign_creative_releases", ["workspace_id"])
    op.create_index("ix_campaign_creative_releases_campaign_id", "campaign_creative_releases", ["campaign_id"])

    op.create_table(
        "campaign_enquiries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("campaign_id", sa.String(36), sa.ForeignKey("campaigns.id"), nullable=False),
        sa.Column("contact_ref", sa.String(120), nullable=False),
        sa.Column("received_at_utc", sa.String(40), nullable=False),
        sa.Column("owner_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("backup_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reply_due_utc", sa.String(40), nullable=True),
        sa.Column("first_replied_at_utc", sa.String(40), nullable=True),
        sa.Column("primary_creative_key", sa.String(80), nullable=True),
        sa.Column("primary_pillar", sa.Integer(), nullable=True),
        sa.Column("attribution_confidence", sa.String(24), nullable=False, server_default="unknown"),
        sa.Column("keyword_only", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("additional_touches", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("booking_ref", sa.String(120), nullable=True),
        sa.Column("booking_status", sa.String(24), nullable=True),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("retention_expires_at", sa.String(40), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_campaign_enquiries_campaign_id", "campaign_enquiries", ["campaign_id"])
    op.create_index("ix_campaign_enquiries_workspace_id", "campaign_enquiries", ["workspace_id"])

    op.create_table(
        "campaign_metric_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("campaign_id", sa.String(36), sa.ForeignKey("campaigns.id"), nullable=False),
        sa.Column("creative_key", sa.String(80), nullable=True),
        sa.Column("platform", sa.String(40), nullable=False),
        sa.Column("period_start_utc", sa.String(40), nullable=False),
        sa.Column("period_end_utc", sa.String(40), nullable=False),
        sa.Column("account_total", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("useful_comments", sa.Integer(), nullable=True),
        sa.Column("messages", sa.Integer(), nullable=True),
        sa.Column("profile_visits", sa.Integer(), nullable=True),
        sa.Column("website_clicks", sa.Integer(), nullable=True),
        sa.Column("views", sa.Integer(), nullable=True),
        sa.Column("watch_time_seconds", sa.Integer(), nullable=True),
        sa.Column("source", sa.String(40), nullable=False, server_default="manual"),
        sa.Column("created_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_campaign_metric_snapshots_workspace_id", "campaign_metric_snapshots", ["workspace_id"])
    op.create_index("ix_campaign_metric_snapshots_campaign_id", "campaign_metric_snapshots", ["campaign_id"])

    op.create_table(
        "campaign_incidents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("campaign_id", sa.String(36), sa.ForeignKey("campaigns.id"), nullable=False),
        sa.Column("issue_date", sa.String(10), nullable=False),
        sa.Column("bank_id", sa.String(16), nullable=True),
        sa.Column("platform", sa.String(40), nullable=False),
        sa.Column("environment", sa.String(24), nullable=False, server_default="offline"),
        sa.Column("symptom", sa.Text(), nullable=False),
        sa.Column("minutes_lost", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fixed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("resolution", sa.Text(), nullable=True),
        sa.Column("evidence_ref", sa.String(240), nullable=True),
        sa.Column("created_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_campaign_incidents_workspace_id", "campaign_incidents", ["workspace_id"])
    op.create_index("ix_campaign_incidents_campaign_id", "campaign_incidents", ["campaign_id"])


def downgrade():
    op.drop_index("ix_campaign_incidents_campaign_id", table_name="campaign_incidents")
    op.drop_index("ix_campaign_incidents_workspace_id", table_name="campaign_incidents")
    op.drop_table("campaign_incidents")
    op.drop_index("ix_campaign_metric_snapshots_campaign_id", table_name="campaign_metric_snapshots")
    op.drop_index("ix_campaign_metric_snapshots_workspace_id", table_name="campaign_metric_snapshots")
    op.drop_table("campaign_metric_snapshots")
    op.drop_index("ix_campaign_enquiries_workspace_id", table_name="campaign_enquiries")
    op.drop_index("ix_campaign_enquiries_campaign_id", table_name="campaign_enquiries")
    op.drop_table("campaign_enquiries")
    op.drop_index("ix_campaign_creative_releases_campaign_id", table_name="campaign_creative_releases")
    op.drop_index("ix_campaign_creative_releases_workspace_id", table_name="campaign_creative_releases")
    op.drop_table("campaign_creative_releases")
