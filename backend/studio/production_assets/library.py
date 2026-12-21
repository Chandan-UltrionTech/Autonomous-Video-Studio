"""Workspace-scoped compound asset library: register, version, search, inspect, bind, materialize and GC.

Binary content lives in a BlobStore under immutable content-addressed keys. PostgreSQL/SQLite holds metadata,
compound manifests, typed components, dependency edges and production bindings. Every lookup is scoped to the
caller's workspace; there is no hash-based probing across workspaces.
"""

from __future__ import annotations

import hashlib
import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Iterable

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from ..contracts import Error, canonical, digest
from ..db import (
    AssetBlob,
    AssetVersionComponent,
    AssetVersionDependency,
    AssetVersionManifest,
    LibraryVersion,
    MediaAsset,
    ProductionAssetBinding,
    ResourceLease,
    lock_workspace,
    now,
    uid,
)
from .blobstore import BlobRef, BlobStore, final_key
from .manifest import TEXT_FORMATS, AssetManifest, parse_manifest, validate_component_bytes

TEXT_LIMIT = 4 * 1024**2
DEFAULT_COMPONENT_LIMIT = 256 * 1024**2


@dataclass(frozen=True)
class MaterializedFile:
    path: str
    sha256: str
    size: int
    mime: str
    blob_id: str
    version_id: str
    role: str


MIME = {"png": "image/png", "jpeg": "image/jpeg", "webp": "image/webp", "svg": "image/svg+xml",
        "json": "application/json", "gltf": "model/gltf+json", "glb": "model/gltf-binary", "wav": "audio/wav",
        "mp3": "audio/mpeg", "ogg": "audio/ogg", "flac": "audio/flac", "mp4": "video/mp4", "webm": "video/webm",
        "glsl": "text/plain", "js": "text/javascript", "mjs": "text/javascript", "ts": "text/plain",
        "py": "text/x-python", "md": "text/markdown", "txt": "text/plain", "woff2": "font/woff2",
        "ttf": "font/ttf", "otf": "font/otf"}


# ---------------------------------------------------------------------------------------------------------------------
# Blobs
# ---------------------------------------------------------------------------------------------------------------------


def ingest_blob(session, store: BlobStore, *, workspace_id: str, stream: BinaryIO, fmt: str,
                expected_sha256: str | None = None, expected_size: int | None = None,
                max_bytes: int = DEFAULT_COMPONENT_LIMIT, variant: str = "original") -> AssetBlob:
    """Stage, validate format, promote and record a blob. Idempotent per (workspace, sha256, variant)."""
    staged = store.stage(stream, expected_size=expected_size, expected_sha256=expected_sha256, max_bytes=max_bytes)
    existing = session.scalar(select(AssetBlob).where(AssetBlob.workspace_id == workspace_id,
                                                      AssetBlob.sha256 == staged.sha256, AssetBlob.variant == variant))
    if existing is not None and existing.state == "committed" and store.exists(existing.object_key):
        store.discard(staged)
        return existing
    try:
        # Opaque workspace output is not a library component. Its bytes stay quarantined
        # until the normal project/manifest validators accept them for isolated rendering.
        if (fmt, variant) != ("workspace_output", "checkpoint"):
            _validate_staged(store, staged, fmt)
        key = final_key(workspace_id, staged.sha256, variant)
        ref = store.promote(staged, key)
    except BaseException:
        store.discard(staged)
        raise
    if existing is None:
        existing = AssetBlob(id=uid(), workspace_id=workspace_id, sha256=ref.sha256, size_bytes=ref.size,
                             mime=MIME.get(fmt, "application/octet-stream"), backend=store.backend,
                             object_key=ref.object_key, variant=variant, state="committed",
                             created_at=now(), verified_at=now())
        session.add(existing)
        session.flush()
    else:
        existing.state, existing.verified_at, existing.object_key = "committed", now(), ref.object_key
    return existing


def _validate_staged(store: BlobStore, staged, fmt: str) -> None:
    ref = BlobRef(store.backend, staged.staging_key, staged.sha256, staged.size)
    if staged.local_path is not None:
        with staged.local_path.open("rb") as raw:
            head = raw.read(16)
            raw.seek(0)
            text = raw.read(TEXT_LIMIT + 1) if fmt in TEXT_FORMATS else None
    else:  # S3 staging: read back through the verifying reader
        with store.open_verified(BlobRef(ref.backend, ref.object_key, ref.sha256, ref.size)) as reader:
            body = reader.read(TEXT_LIMIT + 1 if fmt in TEXT_FORMATS else 16)
            head, text = body[:16], body if fmt in TEXT_FORMATS else None
    if text is not None and len(text) > TEXT_LIMIT:
        text = None
    validate_component_bytes(fmt, head, text)


def blob_ref(blob: AssetBlob) -> BlobRef:
    return BlobRef(blob.backend, blob.object_key, blob.sha256, blob.size_bytes)


# ---------------------------------------------------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------------------------------------------------


def _authorized_version(session, workspace_id: str, version_id: str) -> LibraryVersion:
    version = session.get(LibraryVersion, version_id)
    if version is None or version.workspace_id != workspace_id:
        # Identical response for missing and foreign versions: no cross-tenant existence oracle.
        raise Error("NOT_FOUND", "Library version not found.", 404)
    return version


def dependency_closure(session, workspace_id: str, version_ids: Iterable[str], *, required_only=False) -> list[str]:
    seen: list[str] = []
    stack = list(version_ids)
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        _authorized_version(session, workspace_id, current)
        seen.append(current)
        query = select(AssetVersionDependency.to_version_id).where(
            AssetVersionDependency.workspace_id == workspace_id, AssetVersionDependency.from_version_id == current)
        if required_only:
            query = query.where(AssetVersionDependency.required.is_(True))
        stack.extend(session.scalars(query))
    return seen


def register_version(session, store: BlobStore, *, workspace_id: str, owner_id: str, manifest: dict | AssetManifest,
                     files: dict[str, BinaryIO] | None = None, existing_blobs: dict[str, str] | None = None,
                     family_id: str | None = None, parent_id: str | None = None) -> LibraryVersion:
    """Register an immutable compound version. Each component comes from ``files`` (streamed and verified) or from
    an already committed workspace blob (``existing_blobs`` maps path -> blob id)."""
    model = manifest if isinstance(manifest, AssetManifest) else parse_manifest(manifest)
    files, existing_blobs = files or {}, existing_blobs or {}
    paths = {c.path for c in model.components}
    if set(files) | set(existing_blobs) != paths or set(files) & set(existing_blobs):
        raise Error("ASSET_MANIFEST_INVALID", "Supply exactly one byte source for every manifest component.", 422)
    if parent_id is not None:
        parent = _authorized_version(session, workspace_id, parent_id)
        if family_id is not None and family_id != parent.family_id:
            raise Error("ASSET_MANIFEST_INVALID", "A derivative must stay in its parent's family.", 422)
        family_id = parent.family_id
    family_id = family_id or uid()
    for dep in model.dependencies:
        _authorized_version(session, workspace_id, dep.version_id)
    blobs: dict[str, AssetBlob] = {}
    for component in model.components:
        if component.path in files:
            blobs[component.path] = ingest_blob(session, store, workspace_id=workspace_id, stream=files[component.path],
                                                fmt=component.format, expected_sha256=component.sha256)
        else:
            blob = session.get(AssetBlob, existing_blobs[component.path])
            if blob is None or blob.workspace_id != workspace_id or blob.state != "committed" or blob.sha256 != component.sha256:
                raise Error("ASSET_MANIFEST_INVALID", "A referenced blob is unavailable or does not match.", 422)
            blobs[component.path] = blob
    manifest_json = model.model_dump(mode="json")
    manifest_digest = digest(manifest_json)
    lock_workspace(session, workspace_id)
    for attempt in range(5):
        number = 1 + (session.scalar(select(func.max(LibraryVersion.number)).where(
            LibraryVersion.workspace_id == workspace_id, LibraryVersion.family_id == family_id)) or 0)
        version = LibraryVersion(id=uid(), workspace_id=workspace_id, owner_id=owner_id, asset_id=None,
                                 family_id=family_id, parent_id=parent_id, name=model.name, number=number,
                                 sha256=manifest_digest, kind=model.kind, manifest_digest=manifest_digest,
                                 provenance={"origin": model.provenance.origin, "manifest_sha256": manifest_digest},
                                 created_at=now())
        try:
            with session.begin_nested():
                session.add(version)
                session.flush()
                for component in model.components:
                    session.add(AssetVersionComponent(
                        id=uid(), workspace_id=workspace_id, library_version_id=version.id,
                        blob_id=blobs[component.path].id, relative_path=component.path, role=component.role,
                        format=component.format, sha256=component.sha256, details=component.metadata))
                for dep in model.dependencies:
                    session.add(AssetVersionDependency(
                        id=uid(), workspace_id=workspace_id, from_version_id=version.id, to_version_id=dep.version_id,
                        relationship=dep.relationship, required=dep.required))
                session.add(AssetVersionManifest(
                    library_version_id=version.id, workspace_id=workspace_id, kind=model.kind,
                    schema_version=model.schema_version, manifest_digest=manifest_digest, manifest=manifest_json,
                    compatibility=manifest_json["compatibility"], license_snapshot=manifest_json["rights"],
                    tags=model.tags, search_text=_search_text(model), executable=model.executable,
                    review_state="quarantined" if model.provenance.origin == "agent_created" else "available",
                    created_at=now()))
                session.flush()
        except IntegrityError:
            if attempt == 4:
                raise Error("CONFLICT", "Concurrent version allocation did not settle.", 409, True) from None
            continue
        _reject_cycles(session, workspace_id, version.id)
        return version
    raise Error("CONFLICT", "Concurrent version allocation did not settle.", 409, True)


def _reject_cycles(session, workspace_id: str, start: str) -> None:
    path: list[str] = []

    def visit(node: str):
        if node in path:
            raise Error("ASSET_DEPENDENCY_CYCLE", "Required asset dependencies form a cycle.", 422)
        path.append(node)
        for nxt in session.scalars(select(AssetVersionDependency.to_version_id).where(
                AssetVersionDependency.workspace_id == workspace_id, AssetVersionDependency.from_version_id == node,
                AssetVersionDependency.required.is_(True))):
            visit(nxt)
        path.pop()

    visit(start)


def _search_text(model: AssetManifest) -> str:
    words = [model.name, model.description, model.kind, *model.tags, *model.compatibility.runtimes,
             *model.compatibility.actions, model.rights.license]
    return " ".join(w for w in words if w).lower()[:4000]


def promote_reviewed(session, *, workspace_id: str, version_id: str, decision: str) -> AssetVersionManifest:
    """Agent-created assets stay quarantined until manifest, rights and compatibility review."""
    row = session.get(AssetVersionManifest, version_id)
    if row is None or row.workspace_id != workspace_id:
        raise Error("NOT_FOUND", "Library version not found.", 404)
    if decision not in {"available", "rejected"} or row.review_state not in {"quarantined", "inspected"}:
        raise Error("CONFLICT", "This asset is not awaiting review.", 409)
    row.review_state = decision
    return row


def search(session, *, workspace_id: str, query: str = "", kind: str | None = None, runtime: str | None = None,
           tags: list[str] | None = None, limit: int = 20, include_quarantined=False) -> list[dict]:
    q = select(LibraryVersion, AssetVersionManifest).join(
        AssetVersionManifest, AssetVersionManifest.library_version_id == LibraryVersion.id).where(
        LibraryVersion.workspace_id == workspace_id)
    if not include_quarantined:
        q = q.where(AssetVersionManifest.review_state == "available")
    if kind:
        q = q.where(AssetVersionManifest.kind == kind)
    for term in [t for t in query.lower().split() if t][:8]:
        q = q.where(AssetVersionManifest.search_text.like(f"%{term.replace('%', '').replace('_', '')}%"))
    rows = session.execute(q.order_by(LibraryVersion.created_at.desc()).limit(max(1, min(limit, 100)) * 4)).all()
    results = []
    for version, manifest in rows:
        runtimes = manifest.compatibility.get("runtimes", [])
        if runtime and runtime not in runtimes and "any" not in runtimes:
            continue
        if tags and not set(tags) <= set(manifest.tags or []):
            continue
        results.append(_version_view(version, manifest))
        if len(results) >= limit:
            break
    return results


def _version_view(version: LibraryVersion, manifest: AssetVersionManifest | None) -> dict:
    return {"id": version.id, "family_id": version.family_id, "number": version.number, "name": version.name,
            "kind": version.kind, "parent_id": version.parent_id, "manifest_sha256": version.manifest_digest,
            "review_state": manifest.review_state if manifest else "available",
            "compatibility": manifest.compatibility if manifest else {"runtimes": ["any"]},
            "rights": manifest.license_snapshot if manifest else {}, "tags": manifest.tags if manifest else [],
            "created_at": version.created_at}


def inspect(session, *, workspace_id: str, version_id: str) -> dict:
    version = _authorized_version(session, workspace_id, version_id)
    manifest = session.get(AssetVersionManifest, version_id)
    components = session.scalars(select(AssetVersionComponent).where(
        AssetVersionComponent.library_version_id == version_id).order_by(AssetVersionComponent.relative_path)).all()
    deps = session.scalars(select(AssetVersionDependency).where(
        AssetVersionDependency.workspace_id == workspace_id, AssetVersionDependency.from_version_id == version_id)).all()
    view = _version_view(version, manifest)
    view["components"] = [{"path": c.relative_path, "role": c.role, "format": c.format, "sha256": c.sha256,
                           "size": (b.size_bytes if (b := session.get(AssetBlob, c.blob_id)) else None),
                           "metadata": c.details} for c in components]
    view["dependencies"] = [{"version_id": d.to_version_id, "relationship": d.relationship, "required": d.required}
                            for d in deps]
    view["manifest"] = manifest.manifest if manifest else None
    return view


def production_closure(session, workspace_id, version_ids):
    from datetime import datetime

    closure = dependency_closure(session, workspace_id, version_ids, required_only=True)
    for vid in closure:
        manifest = session.get(AssetVersionManifest, vid)
        if manifest is None or manifest.review_state != "available":
            raise Error("ASSET_NOT_APPROVED", "A required library version has not been reviewed.", 409)
        rights = manifest.license_snapshot or {}
        if "production" not in rights.get("allowed_uses", []):
            raise Error("ASSET_NOT_APPROVED", "A required component lacks production rights.", 409)
        if expiry := rights.get("expires_at"):
            try:
                valid = datetime.fromisoformat(expiry) > datetime.fromisoformat(now())
            except (ValueError, TypeError):
                valid = False
            if not valid:
                raise Error("ASSET_NOT_APPROVED", "The component license is expired or invalid.", 409)
    return closure


def bind(session, *, workspace_id: str, job_id: str, version_id: str, purpose: str, destination: str,
         production_run_id: str | None = None, scene_id: str | None = None) -> ProductionAssetBinding:
    """Pin an exact version (never a latest alias) and its required dependency closure to a production."""
    version = _authorized_version(session, workspace_id, version_id)
    manifest = session.get(AssetVersionManifest, version.id)
    if manifest is not None and manifest.review_state != "available":
        raise Error("ASSET_NOT_APPROVED", "This asset version is not approved for production use.", 409)
    closure = production_closure(session, workspace_id, [version_id])
    closure_digest = digest(sorted(_version_digest(session, v) for v in closure))
    existing = session.scalar(select(ProductionAssetBinding).where(
        ProductionAssetBinding.workspace_id == workspace_id, ProductionAssetBinding.job_id == job_id,
        ProductionAssetBinding.library_version_id == version_id, ProductionAssetBinding.destination == destination))
    if existing is not None:
        if existing.dependency_hash != closure_digest:
            raise Error("CONFLICT", "The existing binding no longer matches the dependency closure.", 409)
        return existing
    row = ProductionAssetBinding(id=uid(), workspace_id=workspace_id, job_id=job_id, production_run_id=production_run_id,
                                 scene_id=scene_id, library_version_id=version_id, purpose=purpose[:120],
                                 destination=destination, dependency_hash=closure_digest, created_at=now())
    session.add(row)
    session.flush()
    return row


def _version_digest(session, version_id: str) -> str:
    version = session.get(LibraryVersion, version_id)
    return f"{version_id}:{version.manifest_digest or version.sha256}"


def materialize(session, store: BlobStore, *, workspace_id: str, version_ids: list[str], dest: Path,
                prefix: str = "assets") -> list[MaterializedFile]:
    """Write verified component bytes of versions and their required dependencies under dest/prefix/<version>/..."""
    dest = dest.resolve()
    written: list[MaterializedFile] = []
    for version_id in production_closure(session, workspace_id, version_ids):
        version = session.get(LibraryVersion, version_id)
        components = session.scalars(select(AssetVersionComponent).where(
            AssetVersionComponent.library_version_id == version_id)).all()
        if not components and version.asset_id:
            components = []  # legacy versions are backfilled in migration 0020; absence is an integrity error
        if not components:
            raise Error("ARTIFACT_MISSING", "The library version has no verified components.", 409)
        for component in components:
            blob = session.get(AssetBlob, component.blob_id)
            if blob is None or blob.workspace_id != workspace_id or blob.state != "committed":
                raise Error("ARTIFACT_MISSING", "A component blob is unavailable.", 409)
            relative = f"{prefix}/{version_id}/{component.relative_path}"
            target = (dest / relative).resolve()
            if not target.is_relative_to(dest):
                raise Error("ARTIFACT_INVALID", "Component path escaped the workspace.", 422)
            target.parent.mkdir(parents=True, exist_ok=True)
            sha = hashlib.sha256()
            with store.open_verified(blob_ref(blob)) as reader, target.open("xb") as out:
                while chunk := reader.read(1024 * 1024):
                    sha.update(chunk)
                    out.write(chunk)
            if sha.hexdigest() != component.sha256:
                target.unlink(missing_ok=True)
                raise Error("ARTIFACT_INVALID", "Component digest mismatch during materialization.", 409)
            written.append(MaterializedFile(relative, component.sha256, blob.size_bytes, blob.mime, blob.id,
                                            version_id, component.role))
    manifest = [{"path": f.path, "sha256": f.sha256, "size": f.size, "mime": f.mime, "version_id": f.version_id,
                 "role": f.role} for f in written]
    (dest / prefix).mkdir(parents=True, exist_ok=True)
    (dest / prefix / "library_manifest.json").write_bytes(canonical({"schema_version": "1.0.0", "files": manifest}))
    return written


# ---------------------------------------------------------------------------------------------------------------------
# Garbage collection (mark/sweep under lease; recheck before delete; never touches referenced or recent blobs)
# ---------------------------------------------------------------------------------------------------------------------


def reachable_blob_ids(session, workspace_id: str) -> set[str]:
    from ..db import ArtifactTransfer, WorkspaceCheckpoint

    referenced = set(session.scalars(select(AssetVersionComponent.blob_id).where(
        AssetVersionComponent.workspace_id == workspace_id)))
    referenced |= set(session.scalars(select(WorkspaceCheckpoint.blob_id).where(
        WorkspaceCheckpoint.workspace_id == workspace_id, WorkspaceCheckpoint.blob_id.is_not(None))))
    referenced |= set(session.scalars(select(ArtifactTransfer.blob_id).where(
        ArtifactTransfer.workspace_id == workspace_id, ArtifactTransfer.blob_id.is_not(None),
        ArtifactTransfer.state.not_in(("released", "failed")))))
    return referenced


def collect_garbage(session, store: BlobStore, *, workspace_id: str, holder: str, grace_seconds: int = 86400,
                    dry_run: bool = False) -> dict:
    from datetime import datetime, timedelta, timezone

    lease_until = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat()
    lease = session.scalar(select(ResourceLease).where(ResourceLease.resource_kind == "blob_gc",
                                                       ResourceLease.resource_key == workspace_id))
    if lease is not None and lease.holder_id != holder and lease.lease_until > now():
        raise Error("LEASE_LOST", "Another collector holds this workspace.", 409, True)
    if lease is None:
        lease = ResourceLease(workspace_id=workspace_id, resource_kind="blob_gc", resource_key=workspace_id,
                              holder_id=holder, lease_until=lease_until)
        session.add(lease)
    lease.holder_id, lease.lease_until, lease.heartbeat_at = holder, lease_until, now()
    session.flush()
    cutoff = (datetime.now(timezone.utc) - timedelta(seconds=grace_seconds)).isoformat()
    candidates = session.scalars(select(AssetBlob).where(
        AssetBlob.workspace_id == workspace_id, AssetBlob.state == "committed", AssetBlob.created_at < cutoff)).all()
    swept, kept = [], 0
    for blob in candidates:
        # Recheck reachability immediately before each delete: concurrent registrations may have bound it.
        if blob.id in reachable_blob_ids(session, workspace_id):
            kept += 1
            continue
        if not dry_run:
            blob.state = "tombstoned"
            session.flush()
            store.delete_unreferenced(blob_ref(blob))
        swept.append(blob.id)
    return {"swept": swept, "kept_referenced": kept}


def backfill_legacy_media(session, store: BlobStore, conf, *, workspace_id: str) -> int:
    """Expose pre-0020 single-media library versions as kind=media compound versions without rewriting files."""
    from ..storage import artifact_path

    count = 0
    versions = session.scalars(select(LibraryVersion).where(
        LibraryVersion.workspace_id == workspace_id, LibraryVersion.asset_id.is_not(None))).all()
    for version in versions:
        if session.scalar(select(AssetVersionComponent.id).where(AssetVersionComponent.library_version_id == version.id)):
            continue
        asset = session.get(MediaAsset, version.asset_id)
        source = artifact_path(conf, f"{workspace_id}/{asset.id}")
        fmt = {"image/png": "png", "audio/wav": "wav", "video/mp4": "mp4", "image/jpeg": "jpeg"}.get(asset.mime)
        if fmt is None or not source.is_file():
            continue
        with source.open("rb") as stream:
            blob = ingest_blob(session, store, workspace_id=workspace_id, stream=stream, fmt=fmt,
                               expected_sha256=asset.sha256, expected_size=asset.size)
        session.add(AssetVersionComponent(id=uid(), workspace_id=workspace_id, library_version_id=version.id,
                                          blob_id=blob.id, relative_path=f"media.{fmt}", role="image" if fmt in {"png", "jpeg"}
                                          else "audio" if fmt == "wav" else "footage", format=fmt, sha256=asset.sha256,
                                          details={"legacy_media_asset_id": asset.id}))
        count += 1
    return count


def manifest_bytes(manifest: AssetManifest) -> bytes:
    return json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True).encode()


def stream_bytes(data: bytes) -> io.BytesIO:
    return io.BytesIO(data)


def version_search_filter(text: str):
    return or_(LibraryVersion.name.ilike(f"%{text}%"))
