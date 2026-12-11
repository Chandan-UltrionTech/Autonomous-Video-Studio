from alembic import context
from studio.config import Config
from studio.db import Base, engine


def run_migrations() -> None:
    configuration = Config()
    if context.is_offline_mode():
        context.configure(url=configuration.dsn, target_metadata=Base.metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return

    configuration.data_dir.mkdir(parents=True, exist_ok=True)
    with engine(configuration.dsn).connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
