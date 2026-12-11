import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from studio.config import Config
from studio.db import Artifact, Job, User, Version, Workspace, bootstrap, db, engine

ALEMBIC_FILE = Path(__file__).resolve().parents[1] / "alembic.ini"


@pytest.mark.parametrize("dialect", ["sqlite", "postgresql"])
def test_migration_immutability(tmp_path, monkeypatch, dialect):
    if dialect == "postgresql":
        postgres_dsn = os.getenv("STUDIO_TEST_POSTGRES_DSN")
        if not postgres_dsn:
            pytest.skip("Supply a dedicated PostgreSQL test database to run this case")
        monkeypatch.setenv("DATABASE_URL", postgres_dsn)
    else:
        monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path))
    migration = AlembicConfig(str(ALEMBIC_FILE))
    command.upgrade(migration, "head")
    command.check(migration)

    config = Config()
    suffix = uuid4().hex
    slug = bootstrap(config, f"Migration {suffix}", f"{suffix}@example.test", uuid4().hex)
    with db(config, write=True) as session:
        workspace = session.scalar(select(Workspace).where(Workspace.slug == slug))
        user = session.scalar(select(User).where(User.workspace_id == workspace.id))
        job = Job(
            workspace_id=workspace.id,
            user_id=user.id,
            idempotency_key=suffix,
            request_hash="b" * 64,
            status="awaiting_review",
            config={},
            applied={},
        )
        session.add(job)
        session.flush()
        version = Version(
            job_id=job.id,
            number=1,
            sha256="a" * 64,
            spec={},
            research={},
            qa={"passed": True},
            metadata_={},
            provenance={},
        )
        session.add(version)
        session.flush()
        artifact = Artifact(
            version_id=version.id,
            kind="video",
            storage_key=suffix,
            sha256="a" * 64,
            size=42,
            mime="video/mp4",
            filename="video.mp4",
        )
        session.add(artifact)
        session.flush()
    parameters = {"version": version.id, "artifact": artifact.id}
    attempted_changes = [
        "UPDATE versions SET sha256 = 'forged' WHERE id = :version",
        "DELETE FROM versions WHERE id = :version",
        "UPDATE artifacts SET sha256 = 'forged' WHERE id = :artifact",
        "DELETE FROM artifacts WHERE id = :artifact",
    ]
    if dialect == "sqlite":
        attempted_changes.append("""INSERT OR REPLACE INTO artifacts
            SELECT id, version_id, kind, storage_key, 'forged', size, mime, filename
            FROM artifacts WHERE id = :artifact""")
    else:
        attempted_changes.append("TRUNCATE artifacts")
    for statement in attempted_changes:
        with engine(config.dsn).connect() as connection:
            try:
                with pytest.raises(DBAPIError, match="Studio video versions and artifacts are immutable"):
                    connection.execute(text(statement), parameters)
            finally:
                connection.rollback()
    with db(config) as session:
        assert session.get(Version, version.id).sha256 == "a" * 64
        assert session.get(Artifact, artifact.id).sha256 == "a" * 64
