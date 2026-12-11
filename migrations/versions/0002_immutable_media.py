"""Enforce append-only video versions and artifact records."""

from alembic import op

revision = "0002_immutable_media"
down_revision = "0001_studio_schema"
branch_labels = None
depends_on = None

TABLES = ("versions", "artifacts")
SQLITE_IDENTITIES = {
    "versions": "id = NEW.id OR (job_id = NEW.job_id AND number = NEW.number)",
    "artifacts": "id = NEW.id OR storage_key = NEW.storage_key OR (version_id = NEW.version_id AND kind = NEW.kind)",
}


def upgrade() -> None:
    dialect = op.get_context().dialect.name
    if dialect == "postgresql":
        op.execute("""
            CREATE FUNCTION studio_reject_immutable_media_change() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'Studio video versions and artifacts are immutable' USING ERRCODE = '55000';
            END;
            $$
        """)
        for table in TABLES:
            for operation in ("UPDATE", "DELETE", "TRUNCATE"):
                op.execute(f"""
                    CREATE TRIGGER studio_{table}_{operation.lower()}_immutable
                    BEFORE {operation} ON {table} FOR EACH STATEMENT
                    EXECUTE FUNCTION studio_reject_immutable_media_change()
                """)
    elif dialect == "sqlite":
        for table in TABLES:
            op.execute(f"""
                CREATE TRIGGER studio_{table}_insert_immutable
                BEFORE INSERT ON {table} FOR EACH ROW
                WHEN EXISTS (SELECT 1 FROM {table} WHERE {SQLITE_IDENTITIES[table]})
                BEGIN
                    SELECT RAISE(ABORT, 'Studio video versions and artifacts are immutable');
                END
            """)
            for operation in ("UPDATE", "DELETE"):
                op.execute(f"""
                    CREATE TRIGGER studio_{table}_{operation.lower()}_immutable
                    BEFORE {operation} ON {table} FOR EACH ROW
                    BEGIN
                        SELECT RAISE(ABORT, 'Studio video versions and artifacts are immutable');
                    END
                """)
    else:
        raise RuntimeError(f"The studio migration supports PostgreSQL and SQLite only, not {dialect}.")


def downgrade() -> None:
    dialect = op.get_context().dialect.name
    for table in TABLES:
        for operation in (
            ("UPDATE", "DELETE", "TRUNCATE") if dialect == "postgresql" else ("INSERT", "UPDATE", "DELETE")
        ):
            table_clause = f" ON {table}" if dialect == "postgresql" else ""
            op.execute(f"DROP TRIGGER studio_{table}_{operation.lower()}_immutable{table_clause}")
    if dialect == "postgresql":
        op.execute("DROP FUNCTION studio_reject_immutable_media_change()")
