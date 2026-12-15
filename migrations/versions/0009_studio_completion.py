"""Add provider operations, canonical hybrid timelines, AI edit sessions, and usage project/operation links."""

import sqlalchemy as sa
from alembic import op

revision = "0009_studio_completion"
down_revision = "0008_usage_reporting"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "provider_operations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=True),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=True),
        sa.Column("domain", sa.String(30), nullable=False),
        sa.Column("provider_id", sa.String(40), nullable=False),
        sa.Column("model_id", sa.String(160), nullable=False),
        sa.Column("operation_type", sa.String(40), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("attempt_ref", sa.String(120), nullable=False),
        sa.Column("remote_operation_id", sa.String(240), nullable=True),
        sa.Column("state", sa.String(40), nullable=False),
        sa.Column("dispatch_attempted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("request_snapshot", sa.JSON(), nullable=False),
        sa.Column("result_metadata", sa.JSON(), nullable=False),
        sa.Column("output_asset_id", sa.String(36), sa.ForeignKey("media_assets.id"), nullable=True),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=True),
        sa.Column("observed_cost_usd", sa.Float(), nullable=True),
        sa.Column("cost_basis", sa.String(24), nullable=False),
        sa.Column("error", sa.JSON(), nullable=True),
        sa.Column("lease_owner", sa.String(36), nullable=True),
        sa.Column("lease_until", sa.String(40), nullable=True),
        sa.Column("next_at", sa.String(40), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("workspace_id", "idempotency_key"),
    )
    op.create_index("ix_provider_operations_workspace_id", "provider_operations", ["workspace_id"])
    op.create_index("ix_provider_operations_project_id", "provider_operations", ["project_id"])
    op.create_index("ix_provider_operations_job_id", "provider_operations", ["job_id"])
    op.create_index("ix_provider_operations_state", "provider_operations", ["state"])

    op.create_table(
        "timeline_revisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=True),
        sa.Column("parent_revision_id", sa.String(36), nullable=True),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("timebase_fps", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("total_frames", sa.Integer(), nullable=False),
        sa.Column("timeline_json", sa.JSON(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("edit_instruction", sa.Text(), nullable=True),
        sa.Column("edit_plan", sa.JSON(), nullable=True),
        sa.Column("rendered_version_id", sa.String(36), nullable=True),
        sa.Column("result_metadata", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("project_id", "version_number"),
    )
    op.create_index("ix_timeline_revisions_workspace_id", "timeline_revisions", ["workspace_id"])
    op.create_index("ix_timeline_revisions_project_id", "timeline_revisions", ["project_id"])
    op.create_index("ix_timeline_revisions_job_id", "timeline_revisions", ["job_id"])
    op.create_index("ix_timeline_revisions_status", "timeline_revisions", ["status"])

    op.create_table(
        "edit_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id"), nullable=True),
        sa.Column("base_revision_id", sa.String(36), sa.ForeignKey("timeline_revisions.id"), nullable=False),
        sa.Column("target_revision_id", sa.String(36), nullable=True),
        sa.Column("instruction", sa.Text(), nullable=False),
        sa.Column("edit_plan", sa.JSON(), nullable=False),
        sa.Column("strategy", sa.String(40), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("estimated_cost_usd", sa.Float(), nullable=True),
        sa.Column("actual_cost_usd", sa.Float(), nullable=True),
        sa.Column("execution_log", sa.JSON(), nullable=False),
        sa.Column("error", sa.JSON(), nullable=True),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_edit_sessions_workspace_id", "edit_sessions", ["workspace_id"])
    op.create_index("ix_edit_sessions_project_id", "edit_sessions", ["project_id"])
    op.create_index("ix_edit_sessions_job_id", "edit_sessions", ["job_id"])
    op.create_index("ix_edit_sessions_base_revision_id", "edit_sessions", ["base_revision_id"])
    op.create_index("ix_edit_sessions_status", "edit_sessions", ["status"])

    with op.batch_alter_table("usage") as batch:
        batch.alter_column("job_id", existing_type=sa.String(36), nullable=True)
        batch.add_column(sa.Column("project_id", sa.String(36), nullable=True))
        batch.add_column(sa.Column("operation_id", sa.String(36), nullable=True))
        batch.create_foreign_key("fk_usage_project_id", "projects", ["project_id"], ["id"])
        batch.create_foreign_key("fk_usage_operation_id", "provider_operations", ["operation_id"], ["id"])
    op.create_index("ix_usage_project_id", "usage", ["project_id"])
    op.create_index("ix_usage_operation_id", "usage", ["operation_id"])
    op.execute(
        "UPDATE usage SET project_id = (SELECT jobs.project_id FROM jobs WHERE jobs.id = usage.job_id) "
        "WHERE usage.job_id IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_index("ix_usage_operation_id", table_name="usage")
    op.drop_index("ix_usage_project_id", table_name="usage")
    with op.batch_alter_table("usage") as batch:
        batch.drop_constraint("fk_usage_operation_id", type_="foreignkey")
        batch.drop_constraint("fk_usage_project_id", type_="foreignkey")
        batch.drop_column("operation_id")
        batch.drop_column("project_id")
        batch.alter_column("job_id", existing_type=sa.String(36), nullable=False)

    op.drop_index("ix_edit_sessions_status", table_name="edit_sessions")
    op.drop_index("ix_edit_sessions_base_revision_id", table_name="edit_sessions")
    op.drop_index("ix_edit_sessions_job_id", table_name="edit_sessions")
    op.drop_index("ix_edit_sessions_project_id", table_name="edit_sessions")
    op.drop_index("ix_edit_sessions_workspace_id", table_name="edit_sessions")
    op.drop_table("edit_sessions")

    op.drop_index("ix_timeline_revisions_status", table_name="timeline_revisions")
    op.drop_index("ix_timeline_revisions_job_id", table_name="timeline_revisions")
    op.drop_index("ix_timeline_revisions_project_id", table_name="timeline_revisions")
    op.drop_index("ix_timeline_revisions_workspace_id", table_name="timeline_revisions")
    op.drop_table("timeline_revisions")

    op.drop_index("ix_provider_operations_state", table_name="provider_operations")
    op.drop_index("ix_provider_operations_job_id", table_name="provider_operations")
    op.drop_index("ix_provider_operations_project_id", table_name="provider_operations")
    op.drop_index("ix_provider_operations_workspace_id", table_name="provider_operations")
    op.drop_table("provider_operations")
