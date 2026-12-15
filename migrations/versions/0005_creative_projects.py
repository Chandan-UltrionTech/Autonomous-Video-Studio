"""Add project ownership and backfill each existing job."""

import sqlalchemy as sa
from alembic import op

revision = "0005_creative_projects"
down_revision = "0004_notification_settings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("creation_key", sa.String(128)),
        sa.Column("creation_hash", sa.String(64)),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("workspace_id", "creation_key"),
    )
    op.create_index("ix_projects_workspace_id", "projects", ["workspace_id"])
    op.add_column(
        "jobs",
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id"), nullable=True),
        inline_references=True,
    )
    op.execute("""
        INSERT INTO projects (id, workspace_id, user_id, name, settings, created_at)
        SELECT id, workspace_id, user_id,
               COALESCE(NULLIF(substr(trim(topic), 1, 160), ''), 'Video ' || substr(id, 1, 8)),
               '{}', created_at
        FROM jobs
    """)
    op.execute("UPDATE jobs SET project_id = id")
    op.create_index("ix_jobs_project_id", "jobs", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_jobs_project_id", table_name="jobs")
    op.drop_column("jobs", "project_id")
    op.drop_table("projects")
