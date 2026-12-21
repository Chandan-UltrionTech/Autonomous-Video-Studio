import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from studio.config import Config
from studio.db import (
    Artifact,
    Job,
    LibraryVersion,
    MediaAsset,
    Project,
    User,
    Version,
    Workspace,
    bootstrap,
    db,
    engine,
)

ALEMBIC_FILE = Path(__file__).resolve().parents[1] / "alembic.ini"


@pytest.mark.parametrize("dialect", ["sqlite", "postgresql"])
def test_migration_immutability(tmp_path, monkeypatch, dialect):
    temp_db_name = None
    admin_dsn = None
    if dialect == "postgresql":
        postgres_dsn = os.getenv("STUDIO_TEST_POSTGRES_DSN")
        if not postgres_dsn:
            pytest.skip("Supply a dedicated PostgreSQL test database to run this case")
        parsed_url = make_url(postgres_dsn)
        temp_db_name = f"avs_mig_{uuid4().hex[:12]}"
        admin_dsn = parsed_url.set(database="postgres")
        admin_eng = create_engine(admin_dsn, isolation_level="AUTOCOMMIT")
        try:
            with admin_eng.connect() as conn:
                conn.execute(text(f'CREATE DATABASE "{temp_db_name}"'))
            isolated_dsn = parsed_url.set(database=temp_db_name).render_as_string(hide_password=False)
        except Exception:
            temp_db_name = None
            isolated_dsn = postgres_dsn
        finally:
            admin_eng.dispose()
        monkeypatch.setenv("DATABASE_URL", isolated_dsn)
    else:
        monkeypatch.delenv("DATABASE_URL", raising=False)
    try:
        _run_migration_immutability_check(tmp_path, monkeypatch, dialect)
    finally:
        if temp_db_name and admin_dsn is not None:
            engine.cache_clear()
            admin_eng = create_engine(admin_dsn, isolation_level="AUTOCOMMIT")
            try:
                with admin_eng.connect() as conn:
                    conn.execute(text(f'DROP DATABASE IF EXISTS "{temp_db_name}" WITH (FORCE)'))
            finally:
                admin_eng.dispose()


def _run_migration_immutability_check(tmp_path, monkeypatch, dialect):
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
            topic="An existing video",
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
    command.downgrade(migration, "0004_notification_settings")
    command.upgrade(migration, "head")
    command.check(migration)
    with db(config) as session:
        migrated_job = session.get(Job, job.id)
        project = session.get(Project, migrated_job.project_id)
        assert project.id == job.id
        assert project.workspace_id == workspace.id
        assert project.name == job.topic
        assert session.get(Version, version.id).job_id == job.id
        assert session.get(Artifact, artifact.id).version_id == version.id


    with db(config, write=True) as session:
        asset = MediaAsset(id=str(uuid4()), project_id=project.id, user_id=user.id, label="Test",
                           source_type="upload", role="source", rights="authorized_reuse", sha256="a"*64,
                           source_sha256="b"*64, size=42, mime="image/png", details={})
        session.add(asset)
        session.flush()
        session.add(LibraryVersion(workspace_id=workspace.id, owner_id=user.id, asset_id=asset.id,
                                   family_id=str(uuid4()), name="Test", number=1, sha256=asset.sha256, provenance={}))
    for statement in ["UPDATE library_versions SET name='changed'", "DELETE FROM library_versions",
                      "TRUNCATE library_versions" if dialect == "postgresql"
                      else "INSERT OR REPLACE INTO library_versions SELECT * FROM library_versions"]:
        with engine(config.dsn).connect() as connection:
            expected = "immutable library version"
            if statement == "TRUNCATE library_versions":
                # PostgreSQL checks referencing tables before firing TRUNCATE triggers.
                expected += r'|cannot truncate a table referenced in a foreign key constraint\s+DETAIL:\s+Table "asset_version_components" references "library_versions"'
            with pytest.raises(DBAPIError, match=expected):
                connection.execute(text(statement))
            connection.rollback()
