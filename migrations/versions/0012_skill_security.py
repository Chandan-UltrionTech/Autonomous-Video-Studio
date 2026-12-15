"""Partition skill slugs by scope and require explicit review for imported versions."""

import sqlalchemy as sa
from alembic import op

revision = "0012_skill_security"
down_revision = "0011_production_readiness"
branch_labels = None
depends_on = None

CONVENTION = {"uq": "uq_%(table_name)s_%(column_0_name)s"}


def upgrade():
    if op.get_context().dialect.name == "sqlite":
        constraints = sa.inspect(op.get_bind()).get_unique_constraints("skill_packages")
        name = next(c["name"] for c in constraints if c["column_names"] == ["workspace_id", "slug"])
        with op.batch_alter_table("skill_packages", naming_convention=CONVENTION) as batch:
            batch.drop_constraint(name or "uq_skill_packages_workspace_id", type_="unique")
    else:
        op.drop_constraint("skill_packages_workspace_id_slug_key", "skill_packages", type_="unique")

    for scope, columns in (
        ("personal", ["workspace_id", "owner_user_id", "slug"]),
        ("team", ["workspace_id", "slug"]),
    ):
        predicate = sa.text(f"scope = '{scope}'")
        op.create_index(f"uq_{scope}_skill_slug", "skill_packages", columns, unique=True,
                        sqlite_where=predicate, postgresql_where=predicate)
    op.execute(
        "UPDATE skill_versions SET approval_status = 'pending_review', approved_by = NULL, approved_at = NULL "
        "WHERE approval_status IN ('approved', 'unverified')"
    )


def downgrade():
    duplicates = op.get_bind().execute(sa.text(
        "SELECT 1 FROM skill_packages GROUP BY workspace_id, slug HAVING COUNT(*) > 1 LIMIT 1"
    )).first()
    if duplicates:
        raise RuntimeError("This downgrade requires distinct skill slugs within each workspace. No rows were modified.")
    op.drop_index("uq_team_skill_slug", table_name="skill_packages")
    op.drop_index("uq_personal_skill_slug", table_name="skill_packages")
    with op.batch_alter_table("skill_packages") as batch:
        batch.create_unique_constraint("skill_packages_workspace_id_slug_key", ["workspace_id", "slug"])
