"""Add persistent display_title, manual-override flags, and backfill historic untitled items."""

from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "0015_ux_redesign_display_title"
down_revision = "0014_review_scorecard"
branch_labels = None
depends_on = None


def _provisional_label(prefix: str, created_at: str | None) -> str:
    if created_at:
        try:
            dt = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
            return f"{prefix} — {dt.strftime('%b')} {dt.day}"
        except ValueError:
            pass
    return prefix


def _derive_job_title(topic: str | None, spec: dict | None, brief: str | None, created_at: str | None) -> str:
    for candidate in (topic, (spec or {}).get("title") if isinstance(spec, dict) else None):
        if isinstance(candidate, str) and candidate.strip() and candidate.strip().lower() != "untitled video":
            return candidate.strip()[:200]
    if isinstance(brief, str) and brief.strip():
        first_line = brief.strip().splitlines()[0].strip()
        if first_line:
            return first_line[:120]
    return _provisional_label("New video", created_at)


def upgrade():
    op.add_column("jobs", sa.Column("display_title", sa.String(length=200), nullable=True))
    op.add_column(
        "jobs",
        sa.Column("display_title_manual", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "projects",
        sa.Column("name_manual", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )

    bind = op.get_bind()
    jobs_table = sa.table(
        "jobs",
        sa.column("id", sa.String),
        sa.column("topic", sa.String),
        sa.column("spec", sa.JSON),
        sa.column("brief", sa.Text),
        sa.column("created_at", sa.String),
        sa.column("display_title", sa.String),
    )
    rows = bind.execute(
        sa.select(jobs_table.c.id, jobs_table.c.topic, jobs_table.c.spec, jobs_table.c.brief, jobs_table.c.created_at)
    ).all()
    for job_id, topic, spec, brief, created_at in rows:
        title = _derive_job_title(topic, spec, brief, created_at)
        bind.execute(jobs_table.update().where(jobs_table.c.id == job_id).values(display_title=title))

    projects_table = sa.table(
        "projects",
        sa.column("id", sa.String),
        sa.column("name", sa.String),
        sa.column("creation_key", sa.String),
        sa.column("created_at", sa.String),
        sa.column("name_manual", sa.Boolean),
    )
    proj_rows = bind.execute(
        sa.select(
            projects_table.c.id,
            projects_table.c.name,
            projects_table.c.creation_key,
            projects_table.c.created_at,
        )
    ).all()
    for proj_id, name, creation_key, created_at in proj_rows:
        stripped = (name or "").strip()
        if not stripped or stripped.lower() == "untitled video":
            bind.execute(
                projects_table.update()
                .where(projects_table.c.id == proj_id)
                .values(name=_provisional_label("New project", created_at), name_manual=False)
            )
        elif creation_key is not None:
            bind.execute(
                projects_table.update()
                .where(projects_table.c.id == proj_id)
                .values(name_manual=True)
            )


def downgrade():
    op.drop_column("projects", "name_manual")
    op.drop_column("jobs", "display_title_manual")
    op.drop_column("jobs", "display_title")
