import re
import sqlite3
from contextlib import contextmanager
from functools import lru_cache
from uuid import uuid4

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    delete,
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


class IntelligenceOperation(Base):
    __tablename__ = "intelligence_operations"
    __table_args__ = (
        UniqueConstraint("workspace_id", "requested_by", "idempotency_key"),
        Index("ix_intelligence_queue", "status", "next_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    requested_by: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    operation_type: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(24))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON)
    result: Mapped[list | dict | None] = mapped_column(JSON)
    error: Mapped[dict | None] = mapped_column(JSON)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    lease_token: Mapped[str | None] = mapped_column(String(36))
    next_at: Mapped[str] = mapped_column(String(40), default=now)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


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


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("workspace_id", "creation_key"),
        Index("ix_projects_workspace_updated", "workspace_id", "updated_at", "id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(160))
    name_manual: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    is_draft: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"), index=True)
    draft_expires_at: Mapped[str | None] = mapped_column(String(40))
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    creation_key: Mapped[str | None] = mapped_column(String(128))
    creation_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str | None] = mapped_column(String(40), default=now)


class MediaAsset(Base):
    __tablename__ = "media_assets"
    __table_args__ = (UniqueConstraint("project_id", "source_sha256", "role"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    label: Mapped[str] = mapped_column(String(160))
    source_type: Mapped[str] = mapped_column(String(40))
    role: Mapped[str] = mapped_column(String(40))
    rights: Mapped[str] = mapped_column(String(40))
    source_sha256: Mapped[str] = mapped_column(String(64))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    mime: Mapped[str] = mapped_column(String(80))
    details: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class LibraryVersion(Base):
    __tablename__ = "library_versions"
    __table_args__ = (UniqueConstraint("workspace_id", "family_id", "number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    asset_id: Mapped[str | None] = mapped_column(ForeignKey("media_assets.id"), unique=True)
    family_id: Mapped[str] = mapped_column(String(36))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("library_versions.id"))
    name: Mapped[str] = mapped_column(String(120))
    number: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    provenance: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    kind: Mapped[str] = mapped_column(String(32), default="media", server_default=text("'media'"))
    manifest_digest: Mapped[str | None] = mapped_column(String(64))


class AssetBlob(Base):
    __tablename__ = "asset_blobs"
    __table_args__ = (UniqueConstraint("workspace_id", "sha256", "variant"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    mime: Mapped[str] = mapped_column(String(80))
    backend: Mapped[str] = mapped_column(String(16))
    object_key: Mapped[str] = mapped_column(String(400))
    variant: Mapped[str] = mapped_column(String(32), default="original")
    state: Mapped[str] = mapped_column(String(16), index=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    verified_at: Mapped[str | None] = mapped_column(String(40))


class AssetVersionComponent(Base):
    __tablename__ = "asset_version_components"
    __table_args__ = (UniqueConstraint("library_version_id", "relative_path"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    library_version_id: Mapped[str] = mapped_column(ForeignKey("library_versions.id"), index=True)
    blob_id: Mapped[str] = mapped_column(ForeignKey("asset_blobs.id"), index=True)
    relative_path: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(24))
    format: Mapped[str] = mapped_column(String(16))
    sha256: Mapped[str] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class AssetVersionDependency(Base):
    __tablename__ = "asset_version_dependencies"
    __table_args__ = (UniqueConstraint("from_version_id", "to_version_id", "relationship"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    from_version_id: Mapped[str] = mapped_column(ForeignKey("library_versions.id"), index=True)
    to_version_id: Mapped[str] = mapped_column(ForeignKey("library_versions.id"), index=True)
    relationship: Mapped[str] = mapped_column(String(24))
    required: Mapped[bool] = mapped_column(Boolean, default=True)


class AssetVersionManifest(Base):
    __tablename__ = "asset_version_manifests"
    library_version_id: Mapped[str] = mapped_column(ForeignKey("library_versions.id"), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    schema_version: Mapped[str] = mapped_column(String(16))
    manifest_digest: Mapped[str] = mapped_column(String(64))
    manifest: Mapped[dict] = mapped_column(JSON)
    compatibility: Mapped[dict] = mapped_column(JSON)
    license_snapshot: Mapped[dict] = mapped_column(JSON)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    search_text: Mapped[str] = mapped_column(Text, default="")
    executable: Mapped[bool] = mapped_column(Boolean, default=False)
    review_state: Mapped[str] = mapped_column(String(16), index=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class ProductionAssetBinding(Base):
    __tablename__ = "production_asset_bindings"
    __table_args__ = (UniqueConstraint("job_id", "library_version_id", "destination"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    production_run_id: Mapped[str | None] = mapped_column(String(36), index=True)
    scene_id: Mapped[str | None] = mapped_column(String(80))
    library_version_id: Mapped[str] = mapped_column(ForeignKey("library_versions.id"), index=True)
    purpose: Mapped[str] = mapped_column(String(120))
    destination: Mapped[str] = mapped_column(String(200))
    dependency_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("workspace_id", "idempotency_key"),
        Index("ix_jobs_workspace_updated", "workspace_id", "updated_at", "id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    topic: Mapped[str | None] = mapped_column(String(300))
    display_title: Mapped[str | None] = mapped_column(String(200))
    display_title_manual: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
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
    provider_id: Mapped[str | None] = mapped_column(String(40))
    model_id: Mapped[str | None] = mapped_column(String(160))
    voice_id: Mapped[str | None] = mapped_column(String(200))
    speaker_id: Mapped[str | None] = mapped_column(String(80))
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    sample_rate: Mapped[int | None] = mapped_column(Integer)
    channels: Mapped[int | None] = mapped_column(Integer)
    codec: Mapped[str | None] = mapped_column(String(40))
    details: Mapped[dict] = mapped_column(JSON, default=dict, server_default=text("'{}'"))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class CustomVoice(Base):
    __tablename__ = "custom_voices"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    provider_id: Mapped[str] = mapped_column(String(40))
    provider_voice_id: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    allowed_project_ids: Mapped[list] = mapped_column(JSON, default=list)
    consent_status: Mapped[str] = mapped_column(String(40))
    consent_reference: Mapped[str | None] = mapped_column(String(240))
    consent_recorded_at: Mapped[str | None] = mapped_column(String(40))
    rights_declaration: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), index=True)
    error_message: Mapped[str | None] = mapped_column(String(500))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)
    revoked_at: Mapped[str | None] = mapped_column(String(40))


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
    creative_scorecard: Mapped[dict | None] = mapped_column(JSON)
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
    oauth_grant_id: Mapped[str | None] = mapped_column(String(64), index=True)
    daily_publish_cap: Mapped[int | None] = mapped_column(Integer)
    default_format: Mapped[str | None] = mapped_column(String(24))
    account_metadata: Mapped[dict] = mapped_column(JSON, default=dict, server_default=text("'{}'"))
    last_verified_at: Mapped[str] = mapped_column(String(40), default=now)


class OAuthState(Base):
    __tablename__ = "oauth_states"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    platform: Mapped[str] = mapped_column(String(40))
    encrypted: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[str] = mapped_column(String(40))


class OAuthPendingChannel(Base):
    __tablename__ = "oauth_pending_channels"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    platform: Mapped[str] = mapped_column(String(40))
    oauth_grant_id: Mapped[str] = mapped_column(String(64))
    encrypted: Mapped[str] = mapped_column(Text)
    channels: Mapped[list] = mapped_column(JSON, default=list)
    expires_at: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class GlobalSchedule(Base):
    __tablename__ = "global_schedules"
    __table_args__ = (UniqueConstraint("workspace_id", "format_class"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    format_class: Mapped[str] = mapped_column(String(24))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    timezone: Mapped[str] = mapped_column(String(100), default="UTC")
    release_windows: Mapped[list] = mapped_column(JSON, default=list)
    active_days: Mapped[list] = mapped_column(JSON, default=lambda: [0, 1, 2, 3, 4, 5, 6])
    daily_cap: Mapped[int] = mapped_column(Integer, default=1)
    min_spacing_minutes: Mapped[int] = mapped_column(Integer, default=180)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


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
    delivery_variant_id: Mapped[str | None] = mapped_column(ForeignKey("delivery_variants.id"), index=True)
    outbox_message_id: Mapped[str | None] = mapped_column(String(36))
    release_snapshot: Mapped[dict | None] = mapped_column(JSON)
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


class ProviderOperation(Base):
    __tablename__ = "provider_operations"
    __table_args__ = (UniqueConstraint("workspace_id", "idempotency_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), index=True)
    reservation_id: Mapped[str | None] = mapped_column(ForeignKey("budget_reservations.id"), index=True)
    domain: Mapped[str] = mapped_column(String(30))
    provider_id: Mapped[str] = mapped_column(String(40))
    model_id: Mapped[str] = mapped_column(String(160))
    operation_type: Mapped[str] = mapped_column(String(40))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    attempt_ref: Mapped[str] = mapped_column(String(120))
    remote_operation_id: Mapped[str | None] = mapped_column(String(240))
    state: Mapped[str] = mapped_column(String(40), index=True)
    dispatch_attempted: Mapped[bool] = mapped_column(Boolean, default=False)
    request_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    result_metadata: Mapped[dict] = mapped_column(JSON, default=dict)
    output_asset_id: Mapped[str | None] = mapped_column(ForeignKey("media_assets.id"))
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float)
    observed_cost_usd: Mapped[float | None] = mapped_column(Float)
    cost_basis: Mapped[str] = mapped_column(String(24), default="unavailable")
    error: Mapped[dict | None] = mapped_column(JSON)
    lease_owner: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[str | None] = mapped_column(String(40))
    next_at: Mapped[str] = mapped_column(String(40), default=now)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class TimelineRevision(Base):
    __tablename__ = "timeline_revisions"
    __table_args__ = (UniqueConstraint("project_id", "version_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), index=True)
    parent_revision_id: Mapped[str | None] = mapped_column(String(36))
    version_number: Mapped[int] = mapped_column(Integer)
    timebase_fps: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    total_frames: Mapped[int] = mapped_column(Integer)
    timeline_json: Mapped[dict] = mapped_column(JSON)
    sha256: Mapped[str] = mapped_column(String(64))
    edit_instruction: Mapped[str | None] = mapped_column(Text)
    edit_plan: Mapped[dict | None] = mapped_column(JSON)
    rendered_version_id: Mapped[str | None] = mapped_column(String(36))
    result_metadata: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(30), index=True, default="draft")
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class EditSession(Base):
    __tablename__ = "edit_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), index=True)
    base_revision_id: Mapped[str] = mapped_column(ForeignKey("timeline_revisions.id"), index=True)
    target_revision_id: Mapped[str | None] = mapped_column(String(36))
    instruction: Mapped[str] = mapped_column(Text)
    edit_plan: Mapped[dict] = mapped_column(JSON)
    strategy: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30), index=True)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float)
    actual_cost_usd: Mapped[float | None] = mapped_column(Float)
    execution_log: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[dict | None] = mapped_column(JSON)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class Usage(Base):
    __tablename__ = "usage"
    __table_args__ = (
        Index("ix_usage_workspace_created", "workspace_id", "created_at", "id"),
        Index("ix_usage_job_created", "job_id", "created_at", "id"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"))
    operation_id: Mapped[str | None] = mapped_column(ForeignKey("provider_operations.id"), index=True)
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


class ProductionRun(Base):
    __tablename__ = "production_runs"
    __table_args__ = (UniqueConstraint("workspace_id", "thread_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), index=True)
    parent_run_id: Mapped[str | None] = mapped_column(String(36))
    graph_name: Mapped[str] = mapped_column(String(64))
    graph_version: Mapped[str] = mapped_column(String(32))
    workflow_engine: Mapped[str] = mapped_column(String(32), default="langgraph_v1")
    thread_id: Mapped[str] = mapped_column(String(160), index=True)
    status: Mapped[str] = mapped_column(String(40), index=True)
    current_node: Mapped[str | None] = mapped_column(String(64))
    feature_flags: Mapped[dict] = mapped_column(JSON, default=dict)
    model_policy: Mapped[dict] = mapped_column(JSON, default=dict)
    budget_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    checkpoint_meta: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    production_run_id: Mapped[str] = mapped_column(ForeignKey("production_runs.id"), index=True)
    agent_id: Mapped[str] = mapped_column(String(64), index=True)
    agent_version: Mapped[str] = mapped_column(String(32))
    scene_id: Mapped[str | None] = mapped_column(String(80), index=True)
    node_name: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), index=True)
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    provider: Mapped[str | None] = mapped_column(String(40))
    model: Mapped[str | None] = mapped_column(String(200))
    reasoning_effort: Mapped[str | None] = mapped_column(String(32))
    skill_versions: Mapped[list] = mapped_column(JSON, default=list)
    input_hashes: Mapped[dict] = mapped_column(JSON, default=dict)
    output_artifact_ids: Mapped[list] = mapped_column(JSON, default=list)
    tool_calls: Mapped[list] = mapped_column(JSON, default=list)
    usage: Mapped[dict] = mapped_column(JSON, default=dict)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float)
    actual_cost_usd: Mapped[float | None] = mapped_column(Float)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class CreativeArtifact(Base):
    __tablename__ = "creative_artifacts"
    __table_args__ = (UniqueConstraint("production_run_id", "artifact_type", "scene_key", "version_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), index=True)
    production_run_id: Mapped[str] = mapped_column(ForeignKey("production_runs.id"), index=True)
    agent_run_id: Mapped[str | None] = mapped_column(ForeignKey("agent_runs.id"), index=True)
    scene_id: Mapped[str | None] = mapped_column(String(80), index=True)
    scene_key: Mapped[str] = mapped_column(String(80), default="_global")
    artifact_type: Mapped[str] = mapped_column(String(64), index=True)
    schema_version: Mapped[str] = mapped_column(String(24), default="1.0.0")
    version_number: Mapped[int] = mapped_column(Integer, default=1)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str | None] = mapped_column(String(120))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    producer_agent: Mapped[str] = mapped_column(String(64))
    parent_artifact_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class SceneTask(Base):
    __tablename__ = "scene_tasks"
    __table_args__ = (UniqueConstraint("production_run_id", "scene_id", "stage"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    production_run_id: Mapped[str] = mapped_column(ForeignKey("production_runs.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    scene_id: Mapped[str] = mapped_column(String(80), index=True)
    stage: Mapped[str] = mapped_column(String(32))
    task_key: Mapped[str] = mapped_column(String(128))
    dependency_fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), index=True, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[str | None] = mapped_column(String(40))
    next_at: Mapped[str] = mapped_column(String(40), default=now)
    output_artifact_id: Mapped[str | None] = mapped_column(String(36))
    render_storage_key: Mapped[str | None] = mapped_column(String(120))
    render_sha256: Mapped[str | None] = mapped_column(String(64))
    error: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class ArtifactDependency(Base):
    __tablename__ = "artifact_dependencies"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    production_run_id: Mapped[str] = mapped_column(ForeignKey("production_runs.id"), index=True)
    upstream_artifact_id: Mapped[str] = mapped_column(ForeignKey("creative_artifacts.id"), index=True)
    consumer_artifact_id: Mapped[str] = mapped_column(ForeignKey("creative_artifacts.id"), index=True)
    consumer_scene_id: Mapped[str | None] = mapped_column(String(80))
    dependency_kind: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class PlatformProfile(Base):
    __tablename__ = "platform_profiles"
    __table_args__ = (UniqueConstraint("platform", "surface", "spec_version"),)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    platform: Mapped[str] = mapped_column(String(40), index=True)
    surface: Mapped[str] = mapped_column(String(40), index=True)
    spec_version: Mapped[str] = mapped_column(String(32))
    effective_date: Mapped[str] = mapped_column(String(40))
    last_verified_at: Mapped[str] = mapped_column(String(40))
    source_urls: Mapped[list] = mapped_column(JSON, default=list)
    accepted_constraints: Mapped[dict] = mapped_column(JSON, default=dict)
    recommended_output: Mapped[dict] = mapped_column(JSON, default=dict)
    cover_rules: Mapped[dict] = mapped_column(JSON, default=dict)
    safe_zone_rules: Mapped[dict] = mapped_column(JSON, default=dict)
    account_requirements: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), index=True)
    profile_hash: Mapped[str] = mapped_column(String(64))


class ProductionTarget(Base):
    __tablename__ = "production_targets"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    platform_profile_id: Mapped[str] = mapped_column(ForeignKey("platform_profiles.id"), index=True)
    profile_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    profile_snapshot_hash: Mapped[str] = mapped_column(String(64))
    publish_account_id: Mapped[str | None] = mapped_column(ForeignKey("publish_accounts.id"), index=True)
    export_only: Mapped[bool] = mapped_column(Boolean, default=False)
    desired_metadata: Mapped[dict] = mapped_column(JSON, default=dict)
    selection_order: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(40), index=True, default="planned")
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class OutputPlan(Base):
    __tablename__ = "output_plans"
    __table_args__ = (UniqueConstraint("job_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    source_contract_hash: Mapped[str] = mapped_column(String(64))
    creative_plan_hash: Mapped[str | None] = mapped_column(String(64))
    targets_hash: Mapped[str] = mapped_column(String(64))
    plan_json: Mapped[dict] = mapped_column(JSON, default=dict)
    immutable_digest: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class DeliverySet(Base):
    __tablename__ = "delivery_sets"
    __table_args__ = (UniqueConstraint("job_id", "set_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    source_version_id: Mapped[str] = mapped_column(ForeignKey("versions.id"), index=True)
    set_number: Mapped[int] = mapped_column(Integer)
    manifest_json: Mapped[dict] = mapped_column(JSON, default=dict)
    manifest_sha256: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[str] = mapped_column(String(40), index=True, default="qa_pending")
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class DeliveryVariant(Base):
    __tablename__ = "delivery_variants"
    __table_args__ = (UniqueConstraint("delivery_set_id", "target_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    delivery_set_id: Mapped[str] = mapped_column(ForeignKey("delivery_sets.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    source_version_id: Mapped[str] = mapped_column(ForeignKey("versions.id"), index=True)
    target_id: Mapped[str] = mapped_column(ForeignKey("production_targets.id"), index=True)
    platform: Mapped[str] = mapped_column(String(40), index=True)
    surface: Mapped[str] = mapped_column(String(40))
    account_id: Mapped[str | None] = mapped_column(ForeignKey("publish_accounts.id"), index=True)
    profile_snapshot_hash: Mapped[str] = mapped_column(String(64))
    adaptation_strategy: Mapped[str] = mapped_column(String(32))
    render_fingerprint: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str] = mapped_column(String(120))
    media_sha256: Mapped[str] = mapped_column(String(64), index=True)
    cover_storage_key: Mapped[str | None] = mapped_column(String(120))
    cover_sha256: Mapped[str | None] = mapped_column(String(64))
    captions_storage_key: Mapped[str | None] = mapped_column(String(120))
    captions_sha256: Mapped[str | None] = mapped_column(String(64))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    fps: Mapped[float] = mapped_column(Float)
    codec: Mapped[str] = mapped_column(String(32))
    duration_ms: Mapped[int] = mapped_column(Integer)
    file_size: Mapped[int] = mapped_column(Integer)
    audio_attributes: Mapped[dict] = mapped_column(JSON, default=dict)
    qa_json: Mapped[dict] = mapped_column(JSON, default=dict)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    metadata_sha256: Mapped[str] = mapped_column(String(64))
    publish_eligible: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(40), index=True, default="ready_for_approval")
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class DeliveryApproval(Base):
    __tablename__ = "delivery_approvals"
    __table_args__ = (UniqueConstraint("variant_id", "idempotency_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    delivery_set_id: Mapped[str] = mapped_column(ForeignKey("delivery_sets.id"), index=True)
    variant_id: Mapped[str] = mapped_column(ForeignKey("delivery_variants.id"), index=True)
    target_id: Mapped[str] = mapped_column(ForeignKey("production_targets.id"), index=True)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("publish_accounts.id"), index=True)
    asset_hash: Mapped[str] = mapped_column(String(64))
    metadata_hash: Mapped[str] = mapped_column(String(64))
    source_version_hash: Mapped[str] = mapped_column(String(64))
    schedule_hash: Mapped[str] = mapped_column(String(64))
    reviewer_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    decision: Mapped[str] = mapped_column(String(20))
    comments: Mapped[str] = mapped_column(Text, default="")
    release: Mapped[dict | None] = mapped_column(JSON)
    revoked_at: Mapped[str | None] = mapped_column(String(40))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class PriceCard(Base):
    __tablename__ = "price_cards"
    id: Mapped[str] = mapped_column(String(96), primary_key=True)
    provider: Mapped[str] = mapped_column(String(40), index=True)
    model: Mapped[str] = mapped_column(String(160), index=True)
    capability: Mapped[str] = mapped_column(String(40), index=True)
    tariff_unit: Mapped[str] = mapped_column(String(40))
    input_micro_usd: Mapped[int | None] = mapped_column(BigInteger)
    output_micro_usd: Mapped[int | None] = mapped_column(BigInteger)
    cached_read_micro_usd: Mapped[int | None] = mapped_column(BigInteger)
    cached_write_micro_usd: Mapped[int | None] = mapped_column(BigInteger)
    fixed_micro_usd: Mapped[int] = mapped_column(BigInteger, default=0)
    region: Mapped[str] = mapped_column(String(40), default="global")
    tier: Mapped[str] = mapped_column(String(40), default="standard")
    effective_from: Mapped[str] = mapped_column(String(40), index=True)
    effective_until: Mapped[str | None] = mapped_column(String(40))
    source_url: Mapped[str] = mapped_column(String(500))
    verified_at: Mapped[str] = mapped_column(String(40))
    verified_status: Mapped[str] = mapped_column(String(32))
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)


class ProductionQuote(Base):
    __tablename__ = "production_quotes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    quote_hash: Mapped[str] = mapped_column(String(64), index=True)
    request_hash: Mapped[str] = mapped_column(String(64), index=True)
    request_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    targets_snapshot: Mapped[list] = mapped_column(JSON, default=list)
    model_policy_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    tariff_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    low_micro_usd: Mapped[int] = mapped_column(BigInteger)
    expected_micro_usd: Mapped[int] = mapped_column(BigInteger)
    conservative_micro_usd: Mapped[int] = mapped_column(BigInteger)
    shared_expected_micro_usd: Mapped[int] = mapped_column(BigInteger)
    incremental_expected_micro_usd: Mapped[int] = mapped_column(BigInteger)
    unknown_components: Mapped[list] = mapped_column(JSON, default=list)
    assumptions: Mapped[dict] = mapped_column(JSON, default=dict)
    confidence: Mapped[str] = mapped_column(String(32))
    ceiling_micro_usd: Mapped[int | None] = mapped_column(BigInteger)
    authorization_status: Mapped[str] = mapped_column(String(32), index=True, default="pending")
    authorized_by: Mapped[str | None] = mapped_column(String(36))
    authorized_at: Mapped[str | None] = mapped_column(String(40))
    expires_at: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class WorkspaceBudget(Base):
    __tablename__ = "workspace_budgets"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    daily_cap_micro_usd: Mapped[int] = mapped_column(BigInteger, default=10_000_000)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class BudgetReservation(Base):
    __tablename__ = "budget_reservations"
    __table_args__ = (UniqueConstraint("workspace_id", "idempotency_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), index=True)
    quote_id: Mapped[str | None] = mapped_column(ForeignKey("production_quotes.id"), index=True)
    intelligence_operation_id: Mapped[str | None] = mapped_column(
        ForeignKey("intelligence_operations.id"), unique=True,
    )
    idempotency_key: Mapped[str] = mapped_column(String(128))
    reserved_micro_usd: Mapped[int] = mapped_column(BigInteger)
    committed_micro_usd: Mapped[int] = mapped_column(BigInteger, default=0)
    settled_micro_usd: Mapped[int] = mapped_column(BigInteger, default=0)
    released_micro_usd: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str] = mapped_column(String(32), index=True, default="active")
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class BudgetMovement(Base):
    __tablename__ = "budget_movements"
    __table_args__ = (UniqueConstraint("workspace_id", "idempotency_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    reservation_id: Mapped[str | None] = mapped_column(ForeignKey("budget_reservations.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), index=True)
    movement_type: Mapped[str] = mapped_column(String(32), index=True)
    amount_micro_usd: Mapped[int] = mapped_column(BigInteger)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class UploadCleanup(Base):
    __tablename__ = "upload_cleanup"
    __table_args__ = (Index("ix_upload_cleanup_due", "state", "due_at"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"))
    provider: Mapped[str] = mapped_column(String(36))
    connection_id: Mapped[str | None] = mapped_column(String(128))
    credential_hash: Mapped[str] = mapped_column(String(64))
    marker: Mapped[str] = mapped_column(String(100), unique=True)
    media_hash: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(BigInteger)
    mime: Mapped[str] = mapped_column(String(128))
    resource: Mapped[str | None] = mapped_column(String(160))
    state: Mapped[str] = mapped_column(String(32))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    claim: Mapped[str | None] = mapped_column(String(36))
    cursor: Mapped[str | None] = mapped_column(Text)
    due_at: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class BillableEvent(Base):
    __tablename__ = "billable_events"
    __table_args__ = (UniqueConstraint("workspace_id", "event_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), index=True)
    operation_id: Mapped[str | None] = mapped_column(ForeignKey("provider_operations.id"), index=True)
    target_id: Mapped[str | None] = mapped_column(String(36), index=True)
    provider: Mapped[str] = mapped_column(String(40), index=True)
    model: Mapped[str | None] = mapped_column(String(160))
    stage: Mapped[str] = mapped_column(String(40), index=True)
    provider_request_id: Mapped[str | None] = mapped_column(String(200))
    event_key: Mapped[str] = mapped_column(String(160))
    usage_metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    cost_micro_usd: Mapped[int | None] = mapped_column(BigInteger)
    cost_basis: Mapped[str] = mapped_column(String(32), default="unavailable")
    tariff_version: Mapped[str | None] = mapped_column(String(64))
    reconciliation_version: Mapped[int] = mapped_column(Integer, default=1)
    allocation_scope: Mapped[str] = mapped_column(String(32), default="shared")
    state: Mapped[str] = mapped_column(String(32), index=True, default="prepared")
    created_at: Mapped[str] = mapped_column(String(40), default=now, index=True)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class SkillPackage(Base):
    __tablename__ = "skill_packages"
    __table_args__ = (
        Index("uq_personal_skill_slug", "workspace_id", "owner_user_id", "slug", unique=True,
              sqlite_where=text("scope = 'personal'"), postgresql_where=text("scope = 'personal'")),
        Index("uq_team_skill_slug", "workspace_id", "slug", unique=True,
              sqlite_where=text("scope = 'team'"), postgresql_where=text("scope = 'team'")),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    slug: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(1024))
    scope: Mapped[str] = mapped_column(String(24), default="personal")
    owner_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    license: Mapped[str] = mapped_column(String(160), default="Workspace Private")
    status: Mapped[str] = mapped_column(String(24), index=True, default="active")
    active_version_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class SkillVersion(Base):
    __tablename__ = "skill_versions"
    __table_args__ = (UniqueConstraint("package_id", "version_number"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    package_id: Mapped[str] = mapped_column(ForeignKey("skill_packages.id"), index=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    version_label: Mapped[str] = mapped_column(String(32))
    package_sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str] = mapped_column(String(120))
    frontmatter: Mapped[dict] = mapped_column(JSON, default=dict)
    instructions: Mapped[str] = mapped_column(Text, default="")
    file_manifest: Mapped[list] = mapped_column(JSON, default=list)
    has_scripts: Mapped[bool] = mapped_column(Boolean, default=False)
    execution_policy: Mapped[str] = mapped_column(String(32), default="instruction_only")
    security_warnings: Mapped[list] = mapped_column(JSON, default=list)
    compatible_providers: Mapped[list] = mapped_column(JSON, default=list)
    supported_roles: Mapped[list] = mapped_column(JSON, default=list)
    approval_status: Mapped[str] = mapped_column(String(24), default="pending_review")
    approved_by: Mapped[str | None] = mapped_column(String(36))
    approved_at: Mapped[str | None] = mapped_column(String(40))
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    lifecycle_state: Mapped[str | None] = mapped_column(String(16))
    source_ref: Mapped[dict | None] = mapped_column(JSON)


class SkillRoleAssignment(Base):
    __tablename__ = "skill_role_assignments"
    __table_args__ = (UniqueConstraint("workspace_id", "project_id", "package_id", "role"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), index=True)
    package_id: Mapped[str] = mapped_column(ForeignKey("skill_packages.id"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("skill_versions.id"))
    role: Mapped[str] = mapped_column(String(40), index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class OutboxMessage(Base):
    __tablename__ = "outbox_messages"
    __table_args__ = (UniqueConstraint("workspace_id", "operation_type", "idempotency_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    operation_type: Mapped[str] = mapped_column(String(48), index=True)
    aggregate_id: Mapped[str] = mapped_column(String(64), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    payload_hash: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), index=True, default="pending")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_at: Mapped[str] = mapped_column(String(40), default=now, index=True)
    lease_owner: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[str | None] = mapped_column(String(40))
    error: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class ResourceLease(Base):
    __tablename__ = "resource_leases"
    __table_args__ = (UniqueConstraint("resource_kind", "resource_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str | None] = mapped_column(ForeignKey("workspaces.id"), index=True)
    resource_kind: Mapped[str] = mapped_column(String(32), index=True)
    resource_key: Mapped[str] = mapped_column(String(120), index=True)
    holder_id: Mapped[str] = mapped_column(String(64), index=True)
    lease_until: Mapped[str] = mapped_column(String(40), index=True)
    heartbeat_at: Mapped[str] = mapped_column(String(40), default=now)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class ArtifactTransfer(Base):
    __tablename__ = "artifact_transfers"
    __table_args__ = (UniqueConstraint("workspace_id", "operation_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    operation_key: Mapped[str] = mapped_column(String(160))
    workspace_session_id: Mapped[str | None] = mapped_column(String(36), index=True)
    connection_fingerprint: Mapped[str] = mapped_column(String(64))
    blob_id: Mapped[str | None] = mapped_column(ForeignKey("asset_blobs.id"))
    library_version_id: Mapped[str | None] = mapped_column(String(36))
    source_sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    mime: Mapped[str] = mapped_column(String(80))
    provider_id: Mapped[str] = mapped_column(String(40))
    provider_file_id: Mapped[str | None] = mapped_column(String(240))
    provider_session_id: Mapped[str | None] = mapped_column(String(240))
    turn_id: Mapped[str | None] = mapped_column(String(240))
    destination: Mapped[str] = mapped_column(String(300))
    state: Mapped[str] = mapped_column(String(24), index=True)
    receipt: Mapped[dict] = mapped_column(JSON, default=dict)
    consumed_evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class WorkspaceSession(Base):
    __tablename__ = "workspace_sessions"
    __table_args__ = (UniqueConstraint("workspace_id", "job_id", "attempt_ref"),
                      Index("ix_workspace_sessions_provider", "provider_id", "provider_session_id"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    production_run_id: Mapped[str | None] = mapped_column(String(36))
    attempt_ref: Mapped[str] = mapped_column(String(120))
    provider_id: Mapped[str] = mapped_column(String(40))
    provider_session_id: Mapped[str | None] = mapped_column(String(240))
    provider_environment_id: Mapped[str | None] = mapped_column(String(240))
    policy_hash: Mapped[str] = mapped_column(String(64))
    policy: Mapped[dict] = mapped_column(JSON, default=dict)
    capability_snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    state: Mapped[str] = mapped_column(String(24), index=True)
    current_checkpoint_id: Mapped[str | None] = mapped_column(String(36))
    lease_owner: Mapped[str | None] = mapped_column(String(64))
    fence: Mapped[int] = mapped_column(Integer, default=0)
    turns_used: Mapped[int] = mapped_column(Integer, default=0)
    tool_calls_used: Mapped[int] = mapped_column(Integer, default=0)
    compute_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    known_turn_ids: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)
    expires_at: Mapped[str | None] = mapped_column(String(40))


class WorkspaceTurn(Base):
    __tablename__ = "workspace_turns"
    __table_args__ = (UniqueConstraint("session_id", "sequence"), UniqueConstraint("session_id", "idempotency_key"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("workspace_sessions.id"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    idempotency_key: Mapped[str] = mapped_column(String(128))
    purpose: Mapped[str] = mapped_column(String(40))
    provider_turn_id: Mapped[str | None] = mapped_column(String(240))
    task_sha256: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(32), index=True)
    event_cursor: Mapped[str | None] = mapped_column(String(240))
    usage: Mapped[dict] = mapped_column(JSON, default=dict)
    outputs: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class WorkspaceCheckpoint(Base):
    __tablename__ = "workspace_checkpoints"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("workspace_sessions.id"), index=True)
    turn_id: Mapped[str | None] = mapped_column(String(36))
    blob_id: Mapped[str | None] = mapped_column(ForeignKey("asset_blobs.id"))
    sha256: Mapped[str] = mapped_column(String(64))
    manifest: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class ToolDefinition(Base):
    __tablename__ = "tool_definitions"
    __table_args__ = (UniqueConstraint("workspace_id", "name", "version"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    version: Mapped[str] = mapped_column(String(32))
    schema_digest: Mapped[str] = mapped_column(String(64))
    provider: Mapped[str] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(300))
    permissions: Mapped[list] = mapped_column(JSON, default=list)
    classification: Mapped[str] = mapped_column(String(16))
    data_policy: Mapped[str] = mapped_column(String(40))
    destinations: Mapped[list] = mapped_column(JSON, default=list)
    cost_model: Mapped[dict] = mapped_column(JSON, default=dict)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=30)
    max_bytes: Mapped[int] = mapped_column(Integer, default=256000)
    sandbox_required: Mapped[bool] = mapped_column(Boolean, default=False)
    approval_status: Mapped[str] = mapped_column(String(24), index=True)
    approved_by: Mapped[str | None] = mapped_column(String(36))
    definition: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class ToolInvocation(Base):
    __tablename__ = "tool_invocations"
    __table_args__ = (UniqueConstraint("workspace_id", "call_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    production_run_id: Mapped[str | None] = mapped_column(String(36))
    role: Mapped[str] = mapped_column(String(40))
    call_id: Mapped[str] = mapped_column(String(128))
    tool_definition_id: Mapped[str] = mapped_column(ForeignKey("tool_definitions.id"))
    tool_name: Mapped[str] = mapped_column(String(100))
    input_hash: Mapped[str] = mapped_column(String(64))
    policy_hash: Mapped[str] = mapped_column(String(64))
    fence: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24), index=True)
    result: Mapped[dict | None] = mapped_column(JSON)
    usage: Mapped[dict] = mapped_column(JSON, default=dict)
    error_code: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class SkillExecution(Base):
    __tablename__ = "skill_executions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), index=True)
    skill_version_id: Mapped[str] = mapped_column(ForeignKey("skill_versions.id"), index=True)
    package_sha256: Mapped[str] = mapped_column(String(64))
    script_path: Mapped[str] = mapped_column(String(240))
    script_sha256: Mapped[str] = mapped_column(String(64))
    argv: Mapped[list] = mapped_column(JSON, default=list)
    input_hashes: Mapped[dict] = mapped_column(JSON, default=dict)
    environment_digest: Mapped[str] = mapped_column(String(120))
    isolation: Mapped[str] = mapped_column(String(40))
    output_hashes: Mapped[dict] = mapped_column(JSON, default=dict)
    exit_status: Mapped[int] = mapped_column(Integer)
    duration_seconds: Mapped[float] = mapped_column(Float)
    evidence_state: Mapped[str] = mapped_column(String(16))  # read | executed | applied
    scene_bindings: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Experiment(Base):
    __tablename__ = "experiments"
    __table_args__ = (UniqueConstraint("production_run_id", "experiment_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    production_run_id: Mapped[str] = mapped_column(ForeignKey("production_runs.id"), index=True)
    experiment_key: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(32))
    concept_id: Mapped[str | None] = mapped_column(String(64))
    scene_id: Mapped[str | None] = mapped_column(String(80))
    input_hash: Mapped[str] = mapped_column(String(64))
    policy_hash: Mapped[str] = mapped_column(String(64))
    operation_id: Mapped[str | None] = mapped_column(String(36))
    parent_id: Mapped[str | None] = mapped_column(String(36))
    runtime_candidate: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(32), index=True)
    output_refs: Mapped[list] = mapped_column(JSON, default=list)
    evaluation_refs: Mapped[list] = mapped_column(JSON, default=list)
    cost_usd: Mapped[float | None] = mapped_column(Float)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    disposition: Mapped[str | None] = mapped_column(String(24))
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class ProductionCandidate(Base):
    __tablename__ = "production_candidates"
    __table_args__ = (UniqueConstraint("production_run_id", "iteration"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    production_run_id: Mapped[str] = mapped_column(ForeignKey("production_runs.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), index=True)
    iteration: Mapped[int] = mapped_column(Integer)
    parent_candidate_id: Mapped[str | None] = mapped_column(String(36))
    source_manifest_sha256: Mapped[str] = mapped_column(String(64))
    video_sha256: Mapped[str] = mapped_column(String(64))
    video_storage_key: Mapped[str | None] = mapped_column(String(160))
    stem_hashes: Mapped[dict] = mapped_column(JSON, default=dict)
    scene_hashes: Mapped[dict] = mapped_column(JSON, default=dict)
    runtime: Mapped[str] = mapped_column(String(40))
    technical_qa: Mapped[dict] = mapped_column(JSON, default=dict)
    evaluations: Mapped[list] = mapped_column(JSON, default=list)
    costs: Mapped[dict] = mapped_column(JSON, default=dict)
    disposition: Mapped[str] = mapped_column(String(24), index=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class BestCandidatePointer(Base):
    __tablename__ = "best_candidate_pointers"
    production_run_id: Mapped[str] = mapped_column(ForeignKey("production_runs.id"), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    candidate_id: Mapped[str] = mapped_column(ForeignKey("production_candidates.id"))
    fence: Mapped[int] = mapped_column(Integer, default=0)
    reason: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class CampaignCommand(Base):
    __tablename__ = "campaign_commands"
    key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class Campaign(Base):
    __tablename__ = "campaigns"
    __table_args__ = (UniqueConstraint("workspace_id", "campaign_key", name="uq_campaigns_workspace_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    campaign_key: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(180))
    audience: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(30), default="en")
    region: Mapped[str] = mapped_column(String(8), default="IN")
    timezone: Mapped[str] = mapped_column(String(100), default="Asia/Kolkata")
    brand_name: Mapped[str] = mapped_column(String(120))
    brand_asset_id: Mapped[str | None] = mapped_column(String(36))
    logo_requirement: Mapped[str] = mapped_column(Text, default="")
    approver_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reply_owner_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reply_backup_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    allowed_account_ids: Mapped[list] = mapped_column(JSON, default=list)
    pillars: Mapped[list] = mapped_column(JSON, default=list)
    source_hash: Mapped[str | None] = mapped_column(String(64))
    policy_revision: Mapped[int] = mapped_column(Integer, default=1)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class CampaignIdea(Base):
    __tablename__ = "campaign_ideas"
    __table_args__ = (UniqueConstraint("workspace_id", "campaign_id", "bank_id", name="uq_campaign_ideas_ws_camp_bank"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id"), index=True)
    bank_id: Mapped[str] = mapped_column(String(16))
    pillar: Mapped[int] = mapped_column(Integer)
    format: Mapped[str] = mapped_column(String(16))
    source_page: Mapped[int] = mapped_column(Integer)
    source_mode: Mapped[str] = mapped_column(String(24))
    current_revision_id: Mapped[str | None] = mapped_column(String(36))
    current_revision_number: Mapped[int] = mapped_column(Integer, default=1)
    evidence_status: Mapped[str] = mapped_column(String(32), default="not_required")
    local_edited: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class CampaignIdeaRevision(Base):
    __tablename__ = "campaign_idea_revisions"
    __table_args__ = (UniqueConstraint("idea_id", "revision_number", name="uq_idea_revisions_idea_seq"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id"))
    idea_id: Mapped[str] = mapped_column(ForeignKey("campaign_ideas.id"), index=True)
    revision_number: Mapped[int] = mapped_column(Integer)
    origin: Mapped[str] = mapped_column(String(24))
    payload: Mapped[dict] = mapped_column(JSON)
    content_hash: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class JobIdeaLink(Base):
    __tablename__ = "job_idea_links"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"), unique=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id"), index=True)
    idea_id: Mapped[str] = mapped_column(ForeignKey("campaign_ideas.id"))
    idea_revision_id: Mapped[str] = mapped_column(ForeignKey("campaign_idea_revisions.id"), index=True)
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class EvidenceSpan(Base):
    __tablename__ = "evidence_spans"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    idea_id: Mapped[str | None] = mapped_column(ForeignKey("campaign_ideas.id"), index=True)
    source_artifact_id: Mapped[str | None] = mapped_column(String(36))
    source_sha256: Mapped[str] = mapped_column(String(64), index=True)
    source_duration_ms: Mapped[int] = mapped_column(Integer)
    in_ms: Mapped[int] = mapped_column(Integer)
    out_ms: Mapped[int] = mapped_column(Integer)
    feature_name: Mapped[str] = mapped_column(String(120))
    claim: Mapped[str] = mapped_column(Text)
    event_tags: Mapped[list] = mapped_column(JSON, default=list)
    dataset_kind: Mapped[str] = mapped_column(String(24), default="fictional")
    permission_ref: Mapped[str | None] = mapped_column(String(180))
    clearance_status: Mapped[str] = mapped_column(String(24), default="pending")
    cleared_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[str | None] = mapped_column(String(40))
    superseded_by_id: Mapped[str | None] = mapped_column(String(36))
    transforms: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class CutSource(Base):
    __tablename__ = "cut_sources"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    child_version_id: Mapped[str] = mapped_column(String(36), unique=True)
    parent_version_id: Mapped[str] = mapped_column(String(36), index=True)
    parent_sha256: Mapped[str] = mapped_column(String(64))
    source_ranges: Mapped[list] = mapped_column(JSON)
    crop_spec: Mapped[dict] = mapped_column(JSON, default=dict)
    caption_decisions: Mapped[dict] = mapped_column(JSON, default=dict)
    narration_decisions: Mapped[dict] = mapped_column(JSON, default=dict)
    cta_text: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="draft")
    needs_fresh_review: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class ReleaseReservation(Base):
    __tablename__ = "release_reservations"
    __table_args__ = (Index("ix_release_reservations_account_date", "account_id", "local_date"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    campaign_id: Mapped[str | None] = mapped_column(ForeignKey("campaigns.id"))
    account_id: Mapped[str] = mapped_column(ForeignKey("publish_accounts.id"))
    expected_remote_account_id: Mapped[str] = mapped_column(String(180))
    variant_id: Mapped[str] = mapped_column(String(64), index=True)
    scheduled_at_utc: Mapped[str] = mapped_column(String(40))
    display_timezone: Mapped[str] = mapped_column(String(100), default="Asia/Kolkata")
    local_date: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(24), default="held")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    approval_hash: Mapped[str | None] = mapped_column(String(64))
    policy_revision: Mapped[int | None] = mapped_column(Integer)
    expires_at: Mapped[str | None] = mapped_column(String(40))
    created_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class CampaignCreativeRelease(Base):
    __tablename__ = "campaign_creative_releases"
    __table_args__ = (UniqueConstraint("workspace_id", "campaign_id", "creative_key", name="uq_creative_release_ws_camp_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id"), index=True)
    creative_key: Mapped[str] = mapped_column(String(80))
    bank_id: Mapped[str | None] = mapped_column(String(16))
    pillar: Mapped[int | None] = mapped_column(Integer)
    is_cut: Mapped[bool] = mapped_column(Boolean, default=False)
    parent_creative_key: Mapped[str | None] = mapped_column(String(80))
    platform_receipts: Mapped[list] = mapped_column(JSON, default=list)
    released_at_utc: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class CampaignEnquiry(Base):
    __tablename__ = "campaign_enquiries"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id"), index=True)
    contact_ref: Mapped[str] = mapped_column(String(120))
    received_at_utc: Mapped[str] = mapped_column(String(40))
    owner_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    backup_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reply_due_utc: Mapped[str | None] = mapped_column(String(40))
    first_replied_at_utc: Mapped[str | None] = mapped_column(String(40))
    primary_creative_key: Mapped[str | None] = mapped_column(String(80))
    primary_pillar: Mapped[int | None] = mapped_column(Integer)
    attribution_confidence: Mapped[str] = mapped_column(String(24), default="unknown")
    keyword_only: Mapped[bool] = mapped_column(Boolean, default=False)
    additional_touches: Mapped[list] = mapped_column(JSON, default=list)
    booking_ref: Mapped[str | None] = mapped_column(String(120))
    booking_status: Mapped[str | None] = mapped_column(String(24))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    retention_expires_at: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[str] = mapped_column(String(40), default=now)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)


class CampaignMetricSnapshot(Base):
    __tablename__ = "campaign_metric_snapshots"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id"), index=True)
    creative_key: Mapped[str | None] = mapped_column(String(80))
    platform: Mapped[str] = mapped_column(String(40))
    period_start_utc: Mapped[str] = mapped_column(String(40))
    period_end_utc: Mapped[str] = mapped_column(String(40))
    account_total: Mapped[bool] = mapped_column(Boolean, default=False)
    useful_comments: Mapped[int | None] = mapped_column(Integer)
    messages: Mapped[int | None] = mapped_column(Integer)
    profile_visits: Mapped[int | None] = mapped_column(Integer)
    website_clicks: Mapped[int | None] = mapped_column(Integer)
    views: Mapped[int | None] = mapped_column(Integer)
    watch_time_seconds: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(40), default="manual")
    created_at: Mapped[str] = mapped_column(String(40), default=now)


class CampaignIncident(Base):
    __tablename__ = "campaign_incidents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id"), index=True)
    issue_date: Mapped[str] = mapped_column(String(10))
    bank_id: Mapped[str | None] = mapped_column(String(16))
    platform: Mapped[str] = mapped_column(String(40))
    environment: Mapped[str] = mapped_column(String(24), default="offline")
    symptom: Mapped[str] = mapped_column(Text)
    minutes_lost: Mapped[int] = mapped_column(Integer, default=0)
    fixed: Mapped[bool] = mapped_column(Boolean, default=False)
    resolution: Mapped[str | None] = mapped_column(Text)
    evidence_ref: Mapped[str | None] = mapped_column(String(240))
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
            cursor.execute("PRAGMA busy_timeout=15000")
            if ":memory:" not in dsn and "mode=ro" not in dsn:
                try:
                    cursor.execute("PRAGMA journal_mode=WAL")
                except sqlite3.OperationalError:
                    pass
            cursor.close()

    return result


@contextmanager
def db(config, *, write=False):
    with Session(engine(config.dsn), expire_on_commit=False) as session:
        if write and session.bind.dialect.name == "sqlite":
            session.execute(text("BEGIN IMMEDIATE"))
        yield session
        if write:
            session.commit()


def lock_workspace(session: Session, workspace_id: str) -> Workspace | None:
    """Acquire a narrow workspace-scoped row lock on PostgreSQL (SQLite already uses BEGIN IMMEDIATE)."""
    if session.bind.dialect.name == "postgresql":
        return session.scalar(select(Workspace).where(Workspace.id == workspace_id).with_for_update().execution_options(populate_existing=True))
    return session.get(Workspace, workspace_id)


def lock_row(session: Session, model, row_id: str):
    """Acquire a row-level FOR UPDATE lock on PostgreSQL for narrow state transitions."""
    if session.bind.dialect.name == "postgresql":
        return session.scalar(select(model).where(model.id == row_id).with_for_update().execution_options(populate_existing=True))
    return session.get(model, row_id)


def with_skip_locked(query, session: Session):
    """Apply SKIP LOCKED on PostgreSQL queue claims to avoid cross-worker blocking."""
    if session.bind.dialect.name == "postgresql":
        return query.with_for_update(skip_locked=True)
    return query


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


def rotate_admin_password(config, workspace_slug: str, email: str, password: str) -> int:
    if len(password) < 14:
        raise ValueError("Use at least 14 characters.")
    with db(config, write=True) as session:
        admin = session.scalar(
            select(User).join(Workspace).where(Workspace.slug == workspace_slug, User.email == email.lower())
        )
        if admin is None or "admin" not in admin.roles:
            raise ValueError("No administrator matches that workspace and email.")
        try:
            if passwords.verify(admin.password_hash, password):
                raise ValueError("Choose a different password.")
        except VerifyMismatchError:
            pass
        admin.password_hash = passwords.hash(password)
        result = session.execute(delete(AuthSession).where(AuthSession.user_id == admin.id))
        session.add(Audit(workspace_id=admin.workspace_id, action="member.password_rotated", subject=admin.id))
        return result.rowcount
