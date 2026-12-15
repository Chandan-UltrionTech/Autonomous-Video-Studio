"""Add draft project lifecycle columns and workspace updated_at query indexes."""

import sqlalchemy as sa
from alembic import op

revision = "0016_ux_redesign_foundations"
down_revision = "0015_ux_redesign_display_title"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "projects",
        sa.Column("is_draft", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("projects", sa.Column("draft_expires_at", sa.String(length=40), nullable=True))
    op.add_column("projects", sa.Column("updated_at", sa.String(length=40), nullable=True))

    bind = op.get_bind()
    projects_table = sa.table(
        "projects",
        sa.column("created_at", sa.String),
        sa.column("updated_at", sa.String),
    )
    bind.execute(
        projects_table.update().where(projects_table.c.updated_at.is_(None)).values(updated_at=projects_table.c.created_at)
    )

    op.create_index("ix_projects_is_draft", "projects", ["is_draft"], unique=False)
    op.create_index("ix_projects_workspace_updated", "projects", ["workspace_id", "updated_at", "id"], unique=False)
    op.create_index("ix_jobs_workspace_updated", "jobs", ["workspace_id", "updated_at", "id"], unique=False)


def downgrade():
    op.drop_index("ix_jobs_workspace_updated", table_name="jobs")
    op.drop_index("ix_projects_workspace_updated", table_name="projects")
    op.drop_index("ix_projects_is_draft", table_name="projects")
    op.drop_column("projects", "updated_at")
    op.drop_column("projects", "draft_expires_at")
    op.drop_column("projects", "is_draft")
