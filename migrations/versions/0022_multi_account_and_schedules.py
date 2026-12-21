"""Multi-account publishing metadata, pending OAuth channel selection, and split global schedules."""
import sqlalchemy as sa
from alembic import op

revision = "0022_multi_account_and_schedules"
down_revision = "0021_upload_cleanup"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("publish_accounts") as batch_op:
        batch_op.add_column(sa.Column("oauth_grant_id", sa.String(64), nullable=True))
        batch_op.add_column(sa.Column("daily_publish_cap", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("default_format", sa.String(24), nullable=True))
        batch_op.add_column(
            sa.Column("account_metadata", sa.JSON(), nullable=False, server_default=sa.text("'{}'"))
        )
        batch_op.create_index("ix_publish_accounts_oauth_grant_id", ["oauth_grant_id"])

    op.create_table(
        "oauth_pending_channels",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("platform", sa.String(40), nullable=False),
        sa.Column("oauth_grant_id", sa.String(64), nullable=False),
        sa.Column("encrypted", sa.Text(), nullable=False),
        sa.Column("channels", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.String(40), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_oauth_pending_channels_workspace_id", "oauth_pending_channels", ["workspace_id"])

    op.create_table(
        "global_schedules",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("format_class", sa.String(24), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("timezone", sa.String(100), nullable=False),
        sa.Column("release_windows", sa.JSON(), nullable=False),
        sa.Column("active_days", sa.JSON(), nullable=False),
        sa.Column("daily_cap", sa.Integer(), nullable=False),
        sa.Column("min_spacing_minutes", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("workspace_id", "format_class", name="uq_global_schedules_workspace_format"),
    )
    op.create_index("ix_global_schedules_workspace_id", "global_schedules", ["workspace_id"])


def downgrade():
    op.drop_index("ix_global_schedules_workspace_id", table_name="global_schedules")
    op.drop_table("global_schedules")
    op.drop_index("ix_oauth_pending_channels_workspace_id", table_name="oauth_pending_channels")
    op.drop_table("oauth_pending_channels")
    with op.batch_alter_table("publish_accounts") as batch_op:
        batch_op.drop_index("ix_publish_accounts_oauth_grant_id")
        batch_op.drop_column("account_metadata")
        batch_op.drop_column("default_format")
        batch_op.drop_column("daily_publish_cap")
        batch_op.drop_column("oauth_grant_id")
