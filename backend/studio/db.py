import re
from contextlib import contextmanager
from functools import lru_cache
from uuid import uuid4

from argon2 import PasswordHasher
from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    select,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from .contracts import Settings, utcnow

passwords = PasswordHasher()


def uid() -> str:
    return str(uuid4())


def now() -> str:
    return utcnow().isoformat()


class Base(DeclarativeBase):
    pass


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    settings: Mapped[dict] = mapped_column(JSON, default=lambda: Settings().model_dump())


class User(Base):
    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("workspace_id", "email"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    email: Mapped[str] = mapped_column(String(254))
    password_hash: Mapped[str] = mapped_column(String(250))
    roles: Mapped[list] = mapped_column(JSON)
    notification_preferences: Mapped[dict] = mapped_column(JSON, default=dict, server_default=text("'{}'"))


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[str] = mapped_column(String(40), index=True)


class LoginWindow(Base):
    __tablename__ = "login_windows"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    started_at: Mapped[str] = mapped_column(String(40))
    attempts: Mapped[int] = mapped_column(Integer)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("workspace_id", "idempotency_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    topic: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(40), index=True)
    config: Mapped[dict] = mapped_column(JSON)
    applied: Mapped[dict] = mapped_column(JSON)
    research: Mapped[dict | None] = mapped_column(JSON)
    spec: Mapped[dict | None] = mapped_column(JSON)
    brief: Mapped[str | None] = mapped_column(Text)
    revision: Mapped[dict | None] = mapped_column(JSON)
    stage1_provider: Mapped[str | None] = mapped_column(String(40))
    stage2_provider: Mapped[str | None] = mapped_column(String(40))
    stage1_model: Mapped[str | None] = mapped_column(String(200))
    stage2_model: Mapped[str | None] = mapped_column(String(200))
    stage2_connection: Mapped[str | None] = mapped_column(String(100))
    stage2_connection_hash: Mapped[str | None] = mapped_column(String(64))
    active_version_id: Mapped[str | None] = mapped_column(String(36))
    remote_id: Mapped[str | None] = mapped_column(String(220))
    attempt_ref: Mapped[str | None] = mapped_column(String(120))
    dispatch_attempted: Mapped[bool] = mapped_column(Boolean, default=False)
    resume_status: Mapped[str | None] = mapped_column(String(40))
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    step_attempt: Mapped[int] = mapped_column(Integer, default=0)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    reserved: Mapped[float] = mapped_column(Float, default=0)
    error: Mapped[dict | None] = mapped_column(JSON)
    lease_owner: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[str | None] = mapped_column(String(40))
    next_at: Mapped[str] = mapped_column(String(40), default=now)
    created_at: Mapped[str] = mapped_column(String(40), default=now, index=True)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class JobEvent(Base):
    __tablename__ = "job_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    status: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(String(240))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class NotificationRead(Base):
    __tablename__ = "notification_reads"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("job_events.id"), primary_key=True)
    dismissed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))


class StageArtifact(Base):
    __tablename__ = "stage_artifacts"
    __table_args__ = (UniqueConstraint("job_id", "attempt_ref", "scene_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    attempt_ref: Mapped[str] = mapped_column(String(120))
    scene_id: Mapped[str] = mapped_column(String(80))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Version(Base):
    __tablename__ = "versions"
    __table_args__ = (UniqueConstraint("job_id", "number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    spec: Mapped[dict] = mapped_column(JSON)
    research: Mapped[dict] = mapped_column(JSON)
    qa: Mapped[dict] = mapped_column(JSON)
    metadata_: Mapped[dict] = mapped_column("metadata", JSON)
    provenance: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Artifact(Base):
    __tablename__ = "artifacts"
    __table_args__ = (UniqueConstraint("version_id", "kind"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id"), index=True)
    kind: Mapped[str] = mapped_column(String(50))
    storage_key: Mapped[str] = mapped_column(String(100), unique=True)
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    mime: Mapped[str] = mapped_column(String(80))
    filename: Mapped[str] = mapped_column(String(80))


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (UniqueConstraint("job_id", "idempotency_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id"))
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    reviewer_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    decision: Mapped[str] = mapped_column(String(20))
    asset_hash: Mapped[str] = mapped_column(String(64))
    metadata_hash: Mapped[str | None] = mapped_column(String(64))
    release: Mapped[dict | None] = mapped_column(JSON)
    comments: Mapped[str] = mapped_column(Text)
    revoked_at: Mapped[str | None] = mapped_column(String(40))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Connection(Base):
    __tablename__ = "connections"
    __table_args__ = (UniqueConstraint("workspace_id", "provider_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    provider_id: Mapped[str] = mapped_column(String(40))
    encrypted: Mapped[str] = mapped_column(Text)
    capabilities: Mapped[dict] = mapped_column(JSON, default=dict)


class Account(Base):
    __tablename__ = "publish_accounts"
    __table_args__ = (UniqueConstraint("workspace_id", "platform", "remote_account_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    platform: Mapped[str] = mapped_column(String(40))
    remote_account_id: Mapped[str] = mapped_column(String(180))
    name: Mapped[str] = mapped_column(String(180))
    status: Mapped[str] = mapped_column(String(40))
    encrypted: Mapped[str] = mapped_column(Text)
    last_verified_at: Mapped[str] = mapped_column(String(40), default=now)


class OAuthState(Base):
    __tablename__ = "oauth_states"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    platform: Mapped[str] = mapped_column(String(40))
    encrypted: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[str] = mapped_column(String(40))


class Publication(Base):
    __tablename__ = "publications"
    __table_args__ = (
        UniqueConstraint("workspace_id", "idempotency_key"),
        UniqueConstraint("workspace_id", "account_id", "asset_hash"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"))
    version_id: Mapped[str] = mapped_column(ForeignKey("versions.id"))
    review_id: Mapped[str] = mapped_column(ForeignKey("reviews.id"))
    account_id: Mapped[str] = mapped_column(ForeignKey("publish_accounts.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    asset_hash: Mapped[str] = mapped_column(String(64))
    metadata_hash: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(40), index=True)
    scheduled_at: Mapped[str | None] = mapped_column(String(40))
    encrypted_upload: Mapped[str | None] = mapped_column(Text)
    remote_post_id: Mapped[str | None] = mapped_column(String(150))
    remote_url: Mapped[str | None] = mapped_column(String(350))
    error: Mapped[str | None] = mapped_column(String(280))
    retries: Mapped[int] = mapped_column(Integer, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[str | None] = mapped_column(String(40))
    next_at: Mapped[str] = mapped_column(String(40), default=now)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Rule(Base):
    __tablename__ = "autopilot_rules"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    config: Mapped[dict] = mapped_column(JSON)
    last_run_at: Mapped[str | None] = mapped_column(String(40))
    last_day: Mapped[str | None] = mapped_column(String(10))
    last_result: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Topic(Base):
    __tablename__ = "autopilot_topics"
    __table_args__ = (UniqueConstraint("workspace_id", "fingerprint"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(300))
    evidence: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Usage(Base):
    __tablename__ = "usage"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"))
    provider: Mapped[str] = mapped_column(String(50))
    model: Mapped[str | None] = mapped_column(String(200))
    stage: Mapped[str] = mapped_column(String(30))
    metrics: Mapped[dict] = mapped_column(JSON)
    amount: Mapped[float | None] = mapped_column(Float)
    basis: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    actor_id: Mapped[str | None] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(70))
    subject: Mapped[str] = mapped_column(String(100))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


@lru_cache
def engine(dsn):
    options = {"pool_pre_ping": True}
    if dsn.startswith("sqlite"):
        options["connect_args"] = {"timeout": 15, "check_same_thread": False}
    result = create_engine(dsn, **options)
    if result.dialect.name == "sqlite":

        @event.listens_for(result, "connect")
        def configure(connection, _record):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return result


@contextmanager
def db(config, *, write=False):
    with Session(engine(config.dsn), expire_on_commit=False) as session:
        if write:
            if session.bind.dialect.name == "sqlite":
                session.execute(text("BEGIN IMMEDIATE"))
            else:
                session.execute(text("SELECT pg_advisory_xact_lock(738132700)"))
        yield session
        if write:
            session.commit()


def create_schema(config):
    config.data_dir.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine(config.dsn))


def bootstrap(config, name, email, password):
    if len(password) < 14:
        raise ValueError("Use at least 14 characters.")
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if not slug or len(slug) > 72:
        raise ValueError("Choose a workspace name that produces a 1–72 character slug.")
    with db(config, write=True) as session:
        if session.scalar(select(Workspace).where(Workspace.slug == slug)):
            raise ValueError("That workspace already exists.")
        workspace = Workspace(name=name, slug=slug)
        session.add(workspace)
        session.flush()
        session.add(
            User(
                workspace_id=workspace.id,
                email=email.lower(),
                password_hash=passwords.hash(password),
                roles=["admin", "producer", "reviewer", "publisher", "viewer"],
            )
        )
    return slug
