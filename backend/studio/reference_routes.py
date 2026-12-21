"""Authenticated project image upload and preview routes."""

from asyncio import Semaphore, timeout
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated
from urllib.parse import unquote
from uuid import NAMESPACE_URL, uuid5

from fastapi import Header, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy import select

from .contracts import (
    DraftCreateInput,
    Error,
    LibraryReuseInput,
    LibraryVersionInput,
    ReferenceInterpretationInput,
    ReferenceKind,
    ReferenceRights,
    ReferenceRole,
    Strict,
    utcnow,
)
from .db import Job, LibraryVersion, MediaAsset, Project, db, lock_workspace, now, uid
from .local_transcript import speech_draft
from .media.project_python import python_sandbox_ready
from .naming import provisional_title
from .projects import interpretation_history, observed_details
from .reference_media import MAX_UPLOAD, REFERENCE_OUTPUTS, check_capacity, save_reference
from .storage import artifact_path, file_hash, store_file
from .workflow import audit, scoped


class CatalogSearchInput(Strict):
    catalog_id: str = Field(default="wikimedia_commons", pattern=r"^[a-z0-9_]+$", max_length=40)
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=8, ge=1, le=20)


class CatalogAcquireInput(Strict):
    catalog_id: str = Field(pattern=r"^[a-z0-9_]+$", max_length=40)
    external_id: str = Field(min_length=1, max_length=200)
    label: str = Field(min_length=1, max_length=160)
    source_url: str = Field(min_length=8, max_length=1000)
    download_url: str = Field(min_length=8, max_length=1000)
    license: str = Field(min_length=1, max_length=120)
    attribution: str = Field(default="", max_length=300)
    expected_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


def register_references(app, conf, Actor):
    from .api import BASE, claims, data, fields

    base = f"{BASE}/projects/{{identifier}}/media"
    active_uploads = Semaphore(2)

    def asset_data(row):
        history = interpretation_history(row)
        details = observed_details(row)
        prov = details.get("catalog_provenance") if isinstance(details, dict) else None
        return fields(row, "id label role rights source_type source_sha256 sha256 mime created_at") | {
            "bytes": row.size,
            "url": f"{BASE}/projects/{row.project_id}/media/{row.id}",
            "details": details,
            **({"provenance": prov} if isinstance(prov, dict) else {}),
            **({"interpretation": history[-1]} if history else {}),
        }

    def scoped_asset(session, actor, project_id, asset_id):
        scoped(session, Project, project_id, actor.workspace_id)
        asset = session.get(MediaAsset, asset_id)
        if asset is None or asset.project_id != project_id:
            raise Error("NOT_FOUND", "That reference was not found.", 404)
        return asset

    def reusable_assets(workspace_id):
        return select(MediaAsset, Project).join(Project, Project.id == MediaAsset.project_id).where(
            Project.workspace_id == workspace_id,
            Project.is_draft.is_(False),
            MediaAsset.rights == "authorized_reuse",
        )

    library = f"{BASE}/production-library/assets"

    def version_data(version):
        return fields(version, "id family_id parent_id name number sha256 created_at") if version else None

    @app.post(f"{library}/{{asset_id}}/versions", status_code=201)
    def save_version(request: Request, actor: Actor, asset_id: str, body: LibraryVersionInput):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            lock_workspace(session, actor.workspace_id)
            source = session.scalar(reusable_assets(actor.workspace_id).where(MediaAsset.id == asset_id))
            if not source:
                raise Error("NOT_FOUND", "Reusable asset unavailable.", 404)
            path = artifact_path(conf, f"{actor.workspace_id}/{source.id}")
            if (source.sha256 != body.expected_sha256 or not path.is_file()
                    or path.stat().st_size != source.size or file_hash(path) != source.sha256):
                raise Error("ARTIFACT_INVALID", "The selected asset changed or is unavailable.", 409)
            parent = scoped(session, LibraryVersion, body.parent_id, actor.workspace_id) if body.parent_id else None
            prior = session.scalar(select(LibraryVersion).where(LibraryVersion.asset_id == source.id))
            if prior:
                if (prior.name, prior.parent_id, prior.sha256) == (body.name, body.parent_id, source.sha256):
                    return data(request, version_data(prior))
                raise Error("VERSION_CONFLICT", "This asset already has a saved version.", 409)
            if parent:
                if (parent.name != body.name or parent.provenance["role"] != source.role
                        or parent.provenance["mime"] != source.mime):
                    raise Error("VERSION_CONFLICT", "Choose matching media type and role.", 409)
                if session.scalar(select(LibraryVersion.id).where(
                        LibraryVersion.family_id == parent.family_id,
                        (LibraryVersion.number > parent.number) | (LibraryVersion.sha256 == source.sha256))):
                    raise Error("VERSION_CONFLICT", "Use the latest version and different content.", 409)
            version = LibraryVersion(
                workspace_id=actor.workspace_id, owner_id=actor.id, asset_id=source.id,
                family_id=parent.family_id if parent else uid(), name=body.name,
                number=parent.number+1 if parent else 1, parent_id=body.parent_id, sha256=source.sha256,
                provenance=fields(source, "source_type source_sha256 role mime rights project_id user_id") |
                    {"license": (source.details or {}).get("catalog_provenance") or {"basis": "user_attestation"}},
            )
            session.add(version)
            session.flush()
            audit(session, actor.workspace_id, actor.id, "library.version_saved", version.id, asset_id=asset_id)
            return data(request, version_data(version))

    @app.get(library)
    def list_library(
        request: Request, actor: Actor, q: Annotated[str, Query(max_length=160)] = "",
        limit: Annotated[int, Query(ge=1, le=50)] = 12, offset: Annotated[int, Query(ge=0, le=10000)] = 0,
    ):
        claims(actor, "produce")
        query = reusable_assets(actor.workspace_id).outerjoin(
            LibraryVersion, LibraryVersion.asset_id == MediaAsset.id).add_columns(LibraryVersion)
        if q.strip():
            query = query.where(MediaAsset.label.icontains(q.strip(), autoescape=True) |
                                LibraryVersion.name.icontains(q.strip(), autoescape=True))
        with db(conf) as session:
            rows = session.execute(query.order_by(MediaAsset.created_at.desc(), MediaAsset.id).offset(offset).limit(limit + 1)).all()
            return data(request, {
                "schema_version": "1.0",
                "items": [fields(asset, "id label role mime sha256 rights") | {
                    "version": version_data(version),
                    "project_name": project.name, "project_id": project.id,
                    "url": f"{BASE}/projects/{project.id}/media/{asset.id}",
                    "license": ((asset.details or {}).get("catalog_provenance") or {}).get("license"),
                } for asset, project, version in rows[:limit]],
                "has_more": len(rows) > limit,
            })

    @app.post(f"{library}/{{asset_id}}/reuse", status_code=201)
    def reuse_library_asset(request: Request, actor: Actor, asset_id: str, body: LibraryReuseInput):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            lock_workspace(session, actor.workspace_id)
            target = scoped(session, Project, body.project_id, actor.workspace_id)
            source = session.scalar(reusable_assets(actor.workspace_id).where(MediaAsset.id == asset_id))
            if source is None or target.is_draft:
                raise Error("NOT_FOUND", "That reusable workspace reference was not found.", 404)
            if source.sha256 != body.expected_sha256:
                raise Error("REFERENCE_STALE", "Reload the library and select the current reference version.", 409)
            existing = session.scalar(select(MediaAsset).where(
                MediaAsset.project_id == target.id, MediaAsset.source_sha256 == source.source_sha256,
                MediaAsset.role == source.role,
            ))
            if existing is not None:
                if (existing.sha256, existing.rights, existing.source_type) != (source.sha256, source.rights, source.source_type):
                    raise Error("REFERENCE_CONFLICT", "The project already has this source with different media or permissions.", 409)
                return data(request, asset_data(existing))
            check_capacity(session, actor.workspace_id, target.id, source.size)
            object_id = str(uuid5(NAMESPACE_URL, f"avs:project:{target.id}:reference:{source.role}:{source.source_sha256}"))
            original = artifact_path(conf, f"{actor.workspace_id}/{source.id}")
            key = f"{actor.workspace_id}/{object_id}"
            destination = artifact_path(conf, key)
            try:
                if original.stat().st_size != source.size or file_hash(original) != source.sha256:
                    raise Error("ARTIFACT_INVALID", "The saved source reference failed integrity verification.", 409)
                if destination.exists():
                    if destination.stat().st_size != source.size or file_hash(destination) != source.sha256:
                        raise Error("ARTIFACT_INVALID", "The copied reference failed integrity verification.", 409)
                else:
                    store_file(conf, key, original, expected_sha256=source.sha256, expected_size=source.size)
            except OSError:
                raise Error("ARTIFACT_INVALID", "The saved reference is unavailable.", 409) from None
            clone = MediaAsset(
                id=object_id, project_id=target.id, user_id=actor.id, label=source.label, source_type=source.source_type,
                role=source.role, rights=source.rights, source_sha256=source.source_sha256, sha256=source.sha256,
                mime=source.mime, size=source.size, details=observed_details(source) | {"reused_from_asset_id": source.id},
            )
            session.add(clone)
            session.flush()
            audit(session, actor.workspace_id, actor.id, "reference.reused", clone.id, project_id=target.id, source_asset_id=source.id)
            return data(request, asset_data(clone))

    @app.get(f"{base}/{{asset_id}}/interpretations")
    def interpretations(request: Request, actor: Actor, identifier: str, asset_id: str):
        with db(conf) as session:
            return data(request, interpretation_history(scoped_asset(session, actor, identifier, asset_id)))

    @app.post(f"{base}/{{asset_id}}/interpretations", status_code=201)
    def interpret(request: Request, actor: Actor, identifier: str, asset_id: str, body: ReferenceInterpretationInput):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            asset = scoped_asset(session, actor, identifier, asset_id)
            history = interpretation_history(asset)
            if body.expected_revision != len(history):
                raise Error("REFERENCE_STALE", "Reload the reference and review its latest interpretation.")
            if len(history) >= 50:
                raise Error("REFERENCE_REVISION_LIMIT", "This reference has reached its interpretation revision limit.")
            revision = {"revision": len(history) + 1, "note": body.note, "decision": body.decision, "created_at": now()}
            asset.details = asset.details | {"interpretation_revisions": [*history, revision]}
            audit(
                session,
                actor.workspace_id,
                actor.id,
                "reference.interpretation_saved",
                asset.id,
                revision=revision["revision"],
            )
            return data(request, revision)

    @app.post(f"{base}/{{asset_id}}/speech-draft")
    def draft_speech(request: Request, actor: Actor, identifier: str, asset_id: str):
        claims(actor, "produce")
        with db(conf) as session:
            asset = scoped_asset(session, actor, identifier, asset_id)
            if asset.mime != "audio/wav":
                raise Error("INVALID_REFERENCE_MEDIA", "Choose a normalized audio reference.", 422)
            path = artifact_path(conf, f"{actor.workspace_id}/{asset.id}")
            digest = asset.sha256
        return data(request, speech_draft(path, digest))

    @app.post(f"{base}/{{asset_id}}/interpretations/auto", status_code=201)
    def auto_interpret(request: Request, actor: Actor, identifier: str, asset_id: str):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            asset = scoped_asset(session, actor, identifier, asset_id)
            history = interpretation_history(asset)
            if len(history) >= 50:
                raise Error("REFERENCE_REVISION_LIMIT", "This reference has reached its interpretation revision limit.")
            facts = observed_details(asset)
            kind = asset.mime.split("/", 1)[0]
            palette = facts.get("palette_on_white") or []
            changes = facts.get("visual_change_seconds") or []
            duration = facts.get("duration_seconds")
            semantic = {
                "subjects": f"{asset.role.replace('_', ' ')} reference ({asset.label})",
                "characters": "Derived only from user label/role; inspect frame visually for character details.",
                "environment": "Inferred from measured palette and contrast.",
                "composition": f"{facts.get('width', '?')}x{facts.get('height', '?')} frame geometry" if facts.get("width") else "Audio-only reference",
                "illustration_style": f"Palette-anchored ({', '.join(palette[:3])})" if palette else "Time-based media aesthetic",
                "camera_movement": "Unknown from static/cut-sampling alone (requires creator confirmation)" if kind != "audio" else "N/A",
                "lighting": "Palette-derived tone; verify highlights/shadows visually." if kind != "audio" else "N/A",
                "mood": f"Aligned with '{asset.role}' direction",
                "pacing": f"{len(changes)} visual change(s) over {duration}s" if duration else "Static reference",
                "transitions": f"Detected visual shifts near {changes[:5]}s" if changes else "Continuous or still",
                "editing_rhythm": "Fast cut cadence" if duration and len(changes) / max(1.0, duration) > 0.6 else "Measured cadence",
                "basis": "measured_facts_plus_conservative_inference",
            }
            note = (
                f"Measured: {facts.get('original_format', kind.upper())}"
                + (f", {facts['width']}x{facts['height']}" if facts.get("width") else "")
                + (f", {duration}s" if duration else "")
                + (f", palette {', '.join(palette[:3])}" if palette else "")
                + f". Semantic draft: {semantic['subjects']}; {semantic['editing_rhythm']}."
            )
            revision = {
                "revision": len(history) + 1,
                "note": note[:1600],
                "decision": "accepted",
                "semantic": semantic,
                "created_at": now(),
            }
            asset.details = asset.details | {"interpretation_revisions": [*history, revision]}
            audit(
                session,
                actor.workspace_id,
                actor.id,
                "reference.interpretation_auto",
                asset.id,
                revision=revision["revision"],
            )
            return data(request, revision)

    @app.get(base)
    def list_media(request: Request, actor: Actor, identifier: str):
        with db(conf) as session:
            scoped(session, Project, identifier, actor.workspace_id)
            items = session.scalars(
                select(MediaAsset)
                .where(MediaAsset.project_id == identifier)
                .order_by(MediaAsset.created_at.desc(), MediaAsset.id)
            )
            assets = [asset_data(row) for row in items]
        can_upload = any(role in {"admin", "producer"} for role in actor.roles)
        return data(request, {"assets": assets, "upload_ready": can_upload and python_sandbox_ready()})

    def authorize_project(identifier, workspace):
        with db(conf) as session:
            scoped(session, Project, identifier, workspace)

    async def _ingest_upload(
        request: Request,
        actor: Actor,
        parent_id: str,
        authorize_fn,
        x_studio_reference_label: str,
        role: ReferenceRole,
        rights: ReferenceRights,
        kind: ReferenceKind,
    ) -> dict:
        await run_in_threadpool(authorize_fn, parent_id)
        try:
            label = unquote(x_studio_reference_label, errors="strict").strip()
        except UnicodeDecodeError:
            raise Error("REFERENCE_LABEL_INVALID", "Enter a reference label encoded as UTF-8.", 422) from None
        if not 0 < len(label) <= 160 or any(ord(character) < 32 for character in label):
            raise Error("REFERENCE_LABEL_INVALID", "Enter a reference label without control characters.", 422)
        if role == "source" and rights != "authorized_reuse":
            raise Error("REFERENCE_REUSE_REQUIRED", "Source material requires permission to reuse it.", 422)
        if request.headers.get("content-type") != "application/octet-stream":
            raise Error("REFERENCE_CONTENT_TYPE", "Send reference bytes as application/octet-stream.", 415)
        length = request.headers.get("content-length", "")
        if length.isdecimal() and len(length) < 20 and int(length) > MAX_UPLOAD:
            raise Error("REFERENCE_TOO_LARGE", "References must be at most 8 MiB.", 413)
        if active_uploads.locked():
            raise Error("REFERENCE_BUSY", "The reference inspector is busy. Try again shortly.", 429, True)
        async with active_uploads:
            if not await run_in_threadpool(python_sandbox_ready):
                raise Error("RUNTIME_NOT_READY", "The isolated reference inspector is unavailable.", 503)
            with TemporaryDirectory(prefix="avs-reference-") as staging:
                source = Path(staging) / "input" / "upload.bin"
                source.parent.mkdir()
                size = 0
                try:
                    async with timeout(45):
                        with source.open("wb") as stream:
                            async for chunk in request.stream():
                                size += len(chunk)
                                if size > MAX_UPLOAD:
                                    raise Error("REFERENCE_TOO_LARGE", "References must be at most 8 MiB.", 413)
                                await run_in_threadpool(stream.write, chunk)
                except TimeoutError:
                    raise Error("REFERENCE_TIMEOUT", "The upload did not finish in time.", 408, True) from None
                if not size:
                    raise Error("INVALID_REFERENCE_MEDIA", "Select a non-empty reference.", 422)
                row = await run_in_threadpool(
                    save_reference,
                    conf,
                    actor,
                    parent_id,
                    source,
                    label=label,
                    role=role,
                    rights=rights,
                    kind=kind,
                )
                return asset_data(row)

    @app.post(base, status_code=201)
    async def upload(
        request: Request,
        actor: Actor,
        identifier: str,
        x_studio_reference_label: Annotated[str, Header(min_length=1, max_length=1920)],
        role: ReferenceRole,
        rights: ReferenceRights,
        kind: ReferenceKind = "image",
    ):
        claims(actor, "produce")
        return data(
            request,
            await _ingest_upload(
                request,
                actor,
                identifier,
                lambda pid: authorize_project(pid, actor.workspace_id),
                x_studio_reference_label,
                role,
                rights,
                kind,
            ),
        )

    @app.post(f"{base}/catalog/search")
    def search_catalog(request: Request, actor: Actor, identifier: str, body: CatalogSearchInput):
        from .licensed_catalog import search_licensed_catalog

        claims(actor, "produce")
        with db(conf) as session:
            scoped(session, Project, identifier, actor.workspace_id)
        return data(request, search_licensed_catalog(body.catalog_id, body.query, limit=body.limit))

    @app.post(f"{base}/catalog/acquire", status_code=201)
    def acquire_catalog(request: Request, actor: Actor, identifier: str, body: CatalogAcquireInput):
        from .licensed_catalog import acquire_catalog_asset

        claims(actor, "produce")
        row = acquire_catalog_asset(
            conf,
            actor,
            identifier,
            catalog_id=body.catalog_id,
            external_id=body.external_id,
            label=body.label,
            source_url=body.source_url,
            download_url=body.download_url,
            license_id=body.license,
            attribution=body.attribution,
            expected_sha256=body.expected_sha256,
        )
        return data(request, asset_data(row))

    @app.get(f"{base}/{{asset_id}}")
    def preview(request: Request, actor: Actor, identifier: str, asset_id: str):
        with db(conf) as session:
            asset = scoped_asset(session, actor, identifier, asset_id)
            path = artifact_path(conf, f"{actor.workspace_id}/{asset.id}")
            if not path.is_file() or path.stat().st_size != asset.size:
                raise Error("ARTIFACT_INVALID", "The stored reference is unavailable.", 503)
            return FileResponse(
                path,
                media_type=asset.mime,
                filename=REFERENCE_OUTPUTS[asset.mime.split("/", 1)[0]][0],
                content_disposition_type="inline",
                headers={
                    "Cache-Control": "private, no-store",
                    "Content-Security-Policy": "default-src 'none'; sandbox",
                },
            )

    def _draft_row(session, actor, draft_id: str) -> Project:
        row = scoped(session, Project, draft_id, actor.workspace_id)
        if not row.is_draft or row.user_id != actor.id:
            raise Error("NOT_FOUND", "That draft session was not found.", 404)
        if row.draft_expires_at and row.draft_expires_at <= now():
            raise Error("DRAFT_EXPIRED", "Your reference draft session expired. Start a fresh draft.", 410)
        return row

    def _draft_payload(session, actor, draft: Project) -> dict:
        items = session.scalars(
            select(MediaAsset)
            .where(MediaAsset.project_id == draft.id)
            .order_by(MediaAsset.created_at.desc(), MediaAsset.id)
        )
        can_upload = any(role in {"admin", "producer"} for role in actor.roles)
        return {
            "id": draft.id,
            "name": draft.name,
            "expires_at": draft.draft_expires_at,
            "created_at": draft.created_at,
            "assets": [asset_data(row) for row in items],
            "upload_ready": can_upload and python_sandbox_ready(),
        }

    def _delete_unreferenced_asset(session, actor, parent_project_id: str, asset_id: str) -> None:
        lock_workspace(session, actor.workspace_id)
        asset = scoped_asset(session, actor, parent_project_id, asset_id)
        if session.scalar(select(LibraryVersion.id).where(LibraryVersion.asset_id == asset.id)):
            raise Error("REFERENCE_IN_USE", "This object is retained by a saved library version.", 409)
        for job_cfg in session.scalars(select(Job.config).where(Job.workspace_id == actor.workspace_id)):
            refs = (job_cfg or {}).get("reference_asset_ids") or []
            if asset.id in refs:
                raise Error("REFERENCE_IN_USE", "This reference is already attached to a video production and cannot be deleted.", 409)
        session.delete(asset)
        session.flush()
        remaining = session.scalar(select(MediaAsset.id).where(MediaAsset.id == asset.id).limit(1))
        if remaining is None:
            path = artifact_path(conf, f"{actor.workspace_id}/{asset.id}")
            if path.is_file():
                path.unlink(missing_ok=True)
        audit(session, actor.workspace_id, actor.id, "reference.deleted", asset_id, project_id=parent_project_id)

    @app.post(f"{BASE}/drafts", status_code=201)
    def create_or_resume_draft(
        request: Request,
        actor: Actor,
        body: DraftCreateInput | None = None,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "produce")
        expires_at = (utcnow() + timedelta(days=7)).isoformat()
        with db(conf, write=True) as session:
            row = None
            if idempotency_key:
                row = session.scalar(
                    select(Project).where(
                        Project.workspace_id == actor.workspace_id,
                        Project.creation_key == f"draft:{actor.id}:{idempotency_key}",
                    )
                )
            if row is None:
                title = (body.title.strip() if body and body.title else None) or provisional_title("Draft")
                ts = now()
                row = Project(
                    workspace_id=actor.workspace_id,
                    user_id=actor.id,
                    name=title[:160],
                    name_manual=False,
                    is_draft=True,
                    draft_expires_at=expires_at,
                    settings={"language": "en", "style_id": "motion_graphics"},
                    creation_key=f"draft:{actor.id}:{idempotency_key}" if idempotency_key else None,
                    created_at=ts,
                    updated_at=ts,
                )
                session.add(row)
                session.flush()
                audit(session, actor.workspace_id, actor.id, "draft.created", row.id)
            elif row.draft_expires_at and row.draft_expires_at <= now():
                row.draft_expires_at = expires_at
                row.updated_at = now()
            return data(request, _draft_payload(session, actor, row))

    @app.get(f"{BASE}/drafts/{{draft_id}}")
    def get_draft(request: Request, actor: Actor, draft_id: str):
        claims(actor, "produce")
        with db(conf) as session:
            draft = _draft_row(session, actor, draft_id)
            return data(request, _draft_payload(session, actor, draft))

    @app.post(f"{BASE}/drafts/{{draft_id}}/media", status_code=201)
    async def upload_draft_media(
        request: Request,
        actor: Actor,
        draft_id: str,
        x_studio_reference_label: Annotated[str, Header(min_length=1, max_length=1920)],
        role: ReferenceRole,
        rights: ReferenceRights,
        kind: ReferenceKind = "image",
    ):
        claims(actor, "produce")

        def _authorize_draft(did: str):
            with db(conf) as session:
                _draft_row(session, actor, did)

        return data(
            request,
            await _ingest_upload(
                request,
                actor,
                draft_id,
                _authorize_draft,
                x_studio_reference_label,
                role,
                rights,
                kind,
            ),
        )

    @app.delete(f"{BASE}/drafts/{{draft_id}}/media/{{asset_id}}")
    def delete_draft_media(request: Request, actor: Actor, draft_id: str, asset_id: str):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            _draft_row(session, actor, draft_id)
            _delete_unreferenced_asset(session, actor, draft_id, asset_id)
            return data(request, {"deleted": True, "asset_id": asset_id})

    @app.delete(f"{base}/{{asset_id}}")
    def delete_project_media(request: Request, actor: Actor, identifier: str, asset_id: str):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            _delete_unreferenced_asset(session, actor, identifier, asset_id)
            return data(request, {"deleted": True, "asset_id": asset_id})
