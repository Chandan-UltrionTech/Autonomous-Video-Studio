from alembic import context
from studio.config import Config
from studio.db import Base, engine

LANGGRAPH_CHECKPOINTER_TABLES = {
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
    "checkpoint_migrations",
}


def _include_name(name, type_, parent_names):
    if type_ == "table" and name in LANGGRAPH_CHECKPOINTER_TABLES:
        return False
    return True


def run_migrations() -> None:
    configuration = Config()
    if context.is_offline_mode():
        context.configure(
            url=configuration.dsn,
            target_metadata=Base.metadata,
            literal_binds=True,
            include_name=_include_name,
        )
        with context.begin_transaction():
            context.run_migrations()
        return

    configuration.data_dir.mkdir(parents=True, exist_ok=True)
    with engine(configuration.dsn).connect() as connection:
        sqlite = connection.dialect.name == "sqlite"
        if sqlite:
            # SQLite batch migrations rebuild parent tables. Verify the complete
            # relation graph before committing the migration and restore enforcement.
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.commit()
            connection.exec_driver_sql("BEGIN IMMEDIATE")
        context.configure(
            connection=connection,
            target_metadata=Base.metadata,
            include_name=_include_name,
        )
        try:
            with context.begin_transaction():
                context.run_migrations()
                if sqlite:
                    if connection.exec_driver_sql("PRAGMA foreign_key_check").first():
                        raise RuntimeError("Migration violated a SQLite foreign key.")
                    connection.commit()
        finally:
            if sqlite:
                connection.rollback()
                connection.exec_driver_sql("PRAGMA foreign_keys=ON")
                connection.commit()


run_migrations()
