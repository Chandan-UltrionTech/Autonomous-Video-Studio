"""Retain immutable library versions against normalized media."""
import sqlalchemy as sa
from alembic import op

revision = "0019_library_versions"
down_revision = "0018_intelligence_finance"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "library_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False, index=True),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("asset_id", sa.String(36), sa.ForeignKey("media_assets.id"), nullable=False, unique=True),
        sa.Column("family_id", sa.String(36), nullable=False),
        sa.Column("parent_id", sa.String(36), sa.ForeignKey("library_versions.id")),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("provenance", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.UniqueConstraint("workspace_id", "family_id", "number"),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("""CREATE FUNCTION avs_library_readonly() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'immutable library version'; END; $$""")
        op.execute("""CREATE TRIGGER immutable_library BEFORE UPDATE OR DELETE ON library_versions
                    FOR EACH ROW EXECUTE FUNCTION avs_library_readonly()""")
        op.execute("""CREATE TRIGGER immutable_library_truncate BEFORE TRUNCATE ON library_versions
                    FOR EACH STATEMENT EXECUTE FUNCTION avs_library_readonly()""")
    else:
        op.execute("""CREATE TRIGGER immutable_library_replace BEFORE INSERT ON library_versions
                    WHEN EXISTS(SELECT 1 FROM library_versions WHERE id=NEW.id OR asset_id=NEW.asset_id
                        OR (workspace_id=NEW.workspace_id AND family_id=NEW.family_id AND number=NEW.number))
                    BEGIN SELECT RAISE(ABORT, 'immutable library version'); END""")
        for action in ("UPDATE", "DELETE"):
            op.execute(f"""CREATE TRIGGER immutable_library_{action} BEFORE {action} ON library_versions
                        BEGIN SELECT RAISE(ABORT, 'immutable library version'); END""")


def downgrade():
    op.drop_table("library_versions")
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP FUNCTION avs_library_readonly()")
