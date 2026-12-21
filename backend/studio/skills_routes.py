"""API endpoints for importing, creating, inspecting, dry-run testing, assigning, rolling back, and exporting Agent Skills."""

from base64 import b64decode
from io import BytesIO
from typing import Literal
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .agents.contracts import AgentRoleId
from .contracts import Error
from .db import IntelligenceOperation, Project, db
from .skills_registry import export_bundled_skill
from .skills_service import (
    MAX_SKILL_ARCHIVE_BYTES,
    MAX_SKILL_MEMBER_COUNT,
    build_markdown_skill_bytes,
    export_skill_package_bytes,
    inspect_skill_markdown,
    inspect_skill_review,
    inspect_skill_zip,
    list_workspace_skills,
    review_skill_version,
    rollback_skill_package,
    save_skill_package,
    set_project_skill_assignments,
    test_skill_dry_run,
    update_skill_state,
)
from .workflow import audit, scoped


class SkillCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1, max_length=64)
    name: str | None = Field(default=None, max_length=120)
    description: str = Field(min_length=1, max_length=1024)
    instructions: str = Field(min_length=1, max_length=120_000)
    license: str = Field(default="Workspace Private", max_length=160)
    scope: str = Field(default="personal")
    supported_roles: list[str] | None = None
    compatible_providers: list[str] | None = None
    target_package_id: str | None = None


class SkillFolderFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1, max_length=255, pattern=r"^[^\x00-\x1f\x7f]+$")
    content_base64: str


class SkillImportJsonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = "SKILL.md"
    content_text: str | None = None
    content_base64: str | None = None
    folder_files: list[SkillFolderFile] | None = Field(default=None, min_length=1, max_length=MAX_SKILL_MEMBER_COUNT)
    scope: str = "personal"
    supported_roles: list[str] | None = None
    compatible_providers: list[str] | None = None
    target_package_id: str | None = None

    @model_validator(mode="after")
    def one_representation(self):
        if sum(value is not None for value in (self.content_text, self.content_base64, self.folder_files)) != 1:
            raise ValueError("Supply exactly one skill package representation.")
        return self


async def _read_upload(request: Request, limit: int) -> bytes:
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > limit:
            raise Error("SKILL_ARCHIVE_TOO_LARGE", "Skill upload exceeds its size limit.", 422)
        raw.extend(chunk)
    return bytes(raw)


def _skill_folder_zip(files: list[SkillFolderFile]) -> bytes:
    buffer = BytesIO()
    seen = set()
    with ZipFile(buffer, "w", ZIP_STORED) as archive:
        for file in sorted(files, key=lambda member: member.path):
            if file.path.endswith("/") or file.path in seen:
                raise Error("SKILL_UNSAFE_ARCHIVE", "Folder contains a duplicate or invalid file path.", 422)
            seen.add(file.path)
            archive.writestr(ZipInfo(file.path), b64decode(file.content_base64, validate=True))
    return buffer.getvalue()


class SkillTestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_id: str | None = None
    role: AgentRoleId = "video_coder"
    provider: str = "auto"
    sample_topic: str = Field(default="Autonomous video production sample", max_length=240)


class SkillSourceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source: str = Field(min_length=1, max_length=600)
    scope: Literal["personal", "team"] = "personal"


class SkillRollbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_id: str


class SkillStatePatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str


class SkillSecurityReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected", "revoked"]
    package_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reason: str = Field(min_length=1, max_length=1000)


class SkillAssignmentItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    package_id: str
    version_id: str | None = None
    role: AgentRoleId
    enabled: bool = True


class ProjectSkillAssignmentsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assignments: list[SkillAssignmentItem]


def register_skills(app, conf, Actor):
    from .api import BASE, claims, data, key_required

    @app.post(f"{BASE}/skills/import-source", status_code=202)
    def post_import_source(request: Request, actor: Actor, body: SkillSourceRequest):
        from .skill_source import enqueue_source, source_view

        claims(actor, "produce")
        if body.scope == "team":
            claims(actor, "admin")
        with db(conf, write=True) as session:
            row = enqueue_source(session, actor, body, key_required(request.headers.get("Idempotency-Key")))
            return data(request, source_view(row))

    @app.get(f"{BASE}/skills/import-source/{{identifier}}")
    def get_import_source(request: Request, actor: Actor, identifier: str):
        from .skill_source import TYPE, source_view

        claims(actor, "produce")
        with db(conf) as session:
            row = scoped(session, IntelligenceOperation, identifier, actor.workspace_id)
            if row.requested_by != actor.id or row.operation_type != TYPE:
                raise Error("NOT_FOUND", "Skill source import not found.", 404)
            return data(request, source_view(row))

    @app.get(f"{BASE}/skills/library")
    def get_skills_library(request: Request, actor: Actor, project_id: str | None = None):
        claims(actor, "produce")
        with db(conf) as session:
            if project_id:
                scoped(session, Project, project_id, actor.workspace_id)
            return data(
                request,
                list_workspace_skills(
                    session,
                    workspace_id=actor.workspace_id,
                    user_id=actor.id,
                    project_id=project_id,
                ),
            )

    @app.post(f"{BASE}/skills", status_code=201)
    def post_create_skill(request: Request, actor: Actor, body: SkillCreateRequest):
        claims(actor, "produce")
        if body.scope == "team":
            claims(actor, "admin")
        md_bytes = build_markdown_skill_bytes(
            slug=body.slug,
            description=body.description,
            instructions=body.instructions,
            license_name=body.license,
        )
        parsed = inspect_skill_markdown(md_bytes)
        with db(conf, write=True) as session:
            saved = save_skill_package(
                session,
                conf,
                workspace_id=actor.workspace_id,
                actor_id=actor.id,
                parsed=parsed,
                scope=body.scope,
                display_name=body.name,
                supported_roles=body.supported_roles,
                compatible_providers=body.compatible_providers,
                target_package_id=body.target_package_id,
            )
            audit(session, actor.workspace_id, actor.id, "skill.saved", saved["id"], scope=body.scope)
            return data(request, saved)

    @app.post(f"{BASE}/skills/import", status_code=201)
    async def post_import_skill(
        request: Request,
        actor: Actor,
        filename: str = "skill.zip",
        scope: str = "personal",
        supported_roles: str | None = None,
        target_package_id: str | None = None,
    ):
        claims(actor, "produce")
        raw_bytes: bytes | None = None
        eff_filename = filename
        roles_list: list[str] | None = (
            [r.strip() for r in supported_roles.split(",") if r.strip()] if supported_roles else None
        )
        providers_list: list[str] | None = None
        eff_scope = scope
        eff_target_pkg = target_package_id

        ctype = request.headers.get("content-type", "")
        if "application/json" in ctype:
            content = await _read_upload(request, 3 * 1024 * 1024)
            try:
                body = SkillImportJsonRequest.model_validate_json(content)
            except ValidationError as exc:
                raise RequestValidationError(exc.errors(include_input=False, include_context=False)) from exc
            eff_filename = body.filename
            eff_scope = body.scope
            roles_list = body.supported_roles
            providers_list = body.compatible_providers
            eff_target_pkg = body.target_package_id
            if body.folder_files is not None or body.content_base64 is not None:
                try:
                    if body.folder_files is not None:
                        raw_bytes = _skill_folder_zip(body.folder_files)
                        eff_filename = "skill.zip"
                    else:
                        raw_bytes = b64decode(body.content_base64 or "", validate=True)
                except ValueError as exc:
                    raise Error("SKILL_INVALID", "Invalid base64 skill archive.", 422) from exc
            elif body.content_text is not None:
                raw_bytes = body.content_text.encode("utf-8")
        else:
            raw_bytes = await _read_upload(request, MAX_SKILL_ARCHIVE_BYTES)

        if not raw_bytes:
            raise Error("SKILL_INVALID", "Skill upload cannot be empty.", 422)
        if len(raw_bytes) > MAX_SKILL_ARCHIVE_BYTES:
            raise Error("SKILL_ARCHIVE_TOO_LARGE", "Skill upload exceeds 2 MB limit.", 422)
        if eff_scope == "team":
            claims(actor, "admin")

        is_zip = eff_filename.lower().endswith(".zip") or raw_bytes[:4] == b"PK\x03\x04"
        parsed = inspect_skill_zip(raw_bytes) if is_zip else inspect_skill_markdown(raw_bytes)

        with db(conf, write=True) as session:
            saved = save_skill_package(
                session,
                conf,
                workspace_id=actor.workspace_id,
                actor_id=actor.id,
                parsed=parsed,
                scope=eff_scope,
                supported_roles=roles_list,
                compatible_providers=providers_list,
                target_package_id=eff_target_pkg,
            )
            audit(
                session,
                actor.workspace_id,
                actor.id,
                "skill.imported",
                saved["id"],
                sha256=parsed["package_sha256"],
                format=parsed["format"],
            )
            return data(request, saved)

    @app.get(f"{BASE}/skills/built-in/{{skill_id}}/download")
    def download_built_in_skill(skill_id: str, actor: Actor):
        raw, digest_sha = export_bundled_skill(skill_id)
        return Response(
            raw,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{skill_id}.zip"',
                "X-Skill-Sha256": digest_sha,
                "Cache-Control": "private, no-store",
            },
        )

    @app.get(f"{BASE}/skills/{{package_id}}/download")
    def get_download_skill(package_id: str, actor: Actor, version_id: str | None = None):
        claims(actor, "produce")
        with db(conf) as session:
            raw, mime, filename, digest_sha = export_skill_package_bytes(
                session,
                conf,
                workspace_id=actor.workspace_id,
                actor_id=actor.id,
                package_id=package_id,
                version_id=version_id,
            )
            return Response(
                raw,
                media_type=mime,
                headers={
                    "Content-Disposition": f'attachment; filename="{filename}"',
                    "X-Skill-Sha256": digest_sha,
                    "Cache-Control": "private, no-store",
                },
            )

    @app.post(f"{BASE}/skills/{{package_id}}/test")
    def post_test_skill(package_id: str, request: Request, actor: Actor, body: SkillTestRequest):
        claims(actor, "produce")
        with db(conf) as session:
            res = test_skill_dry_run(
                session,
                workspace_id=actor.workspace_id,
                actor_id=actor.id,
                package_id=package_id,
                version_id=body.version_id,
                role=body.role,
                provider=body.provider,
                sample_topic=body.sample_topic,
            )
            return data(request, res)

    @app.post(f"{BASE}/skills/{{package_id}}/rollback")
    def post_rollback_skill(package_id: str, request: Request, actor: Actor, body: SkillRollbackRequest):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            saved = rollback_skill_package(
                session,
                workspace_id=actor.workspace_id,
                actor_id=actor.id,
                package_id=package_id,
                version_id=body.version_id,
            )
            audit(session, actor.workspace_id, actor.id, "skill.rolled_back", package_id, version_id=body.version_id)
            return data(request, saved)

    @app.patch(f"{BASE}/skills/{{package_id}}")
    def patch_skill_state(package_id: str, request: Request, actor: Actor, body: SkillStatePatchRequest):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            saved = update_skill_state(
                session,
                workspace_id=actor.workspace_id,
                actor_id=actor.id,
                package_id=package_id,
                status=body.status,
            )
            audit(session, actor.workspace_id, actor.id, "skill.status_updated", package_id, status=body.status)
            return data(request, saved)

    @app.put(f"{BASE}/projects/{{project_id}}/skill-assignments")
    def put_project_skill_assignments(
        project_id: str,
        request: Request,
        actor: Actor,
        body: ProjectSkillAssignmentsRequest,
    ):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            saved = set_project_skill_assignments(
                session,
                workspace_id=actor.workspace_id,
                project_id=project_id,
                actor_id=actor.id,
                assignments=[a.model_dump() for a in body.assignments],
            )
            audit(session, actor.workspace_id, actor.id, "project.skills_assigned", project_id, count=len(saved))
            return data(request, saved)

    @app.get(f"{BASE}/skills/security-review")
    def get_skill_security_review(request: Request, actor: Actor):
        claims(actor, "admin")
        with db(conf, write=True) as session:
            versions = inspect_skill_review(session, workspace_id=actor.workspace_id, actor_id=actor.id)
            audit(session, actor.workspace_id, actor.id, "skill.review_queue_viewed", actor.workspace_id, count=len(versions))
            return data(request, versions)

    @app.post(f"{BASE}/skills/{{package_id}}/versions/{{version_id}}/security-review")
    def post_skill_security_review(
        request: Request, actor: Actor, package_id: str, version_id: str, body: SkillSecurityReviewRequest,
    ):
        claims(actor, "admin")
        with db(conf, write=True) as session:
            result = review_skill_version(
                session, workspace_id=actor.workspace_id, actor_id=actor.id, package_id=package_id,
                version_id=version_id, package_sha256=body.package_sha256, decision=body.decision,
            )
            audit(session, actor.workspace_id, actor.id, "skill.security_reviewed", version_id,
                  package_id=package_id, package_sha256=body.package_sha256, decision=body.decision, reason=body.reason.strip())
            return data(request, result)
