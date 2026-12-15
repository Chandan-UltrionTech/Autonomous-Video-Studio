"""Persist structured human creative review scorecards alongside immutable reviews."""

import sqlalchemy as sa
from alembic import op

revision = "0014_review_scorecard"
down_revision = "0013_publication_snapshot"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("reviews", sa.Column("creative_scorecard", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("reviews", "creative_scorecard")
