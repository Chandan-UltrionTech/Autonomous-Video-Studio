"""Persist exact release target and metadata identity for new publications."""

import sqlalchemy as sa
from alembic import op

revision = "0013_publication_snapshot"
down_revision = "0012_skill_security"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("publications", sa.Column("release_snapshot", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("publications", "release_snapshot")
