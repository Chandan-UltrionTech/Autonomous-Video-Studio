"""Resolve authorized, normalized project and licensed catalog assets for the coding sandbox."""

from hashlib import sha256
from uuid import UUID

from ...contracts import Error
from ...db import MediaAsset, Project
from ...licensed_catalog import validate_catalog_license
from ...storage import artifact_path

MAX_INPUT_BYTES = 384 * 1024


def licensed_coding_assets(conf, session, job, *, scene_asset_ids=None):
    assets, files = [], {}
    remaining = MAX_INPUT_BYTES
    project = session.get(Project, job.project_id) if getattr(job, "project_id", None) else None
    if project is not None and hasattr(project, "workspace_id") and project.workspace_id != job.workspace_id:
        raise Error("REFERENCE_MEDIA_CHANGED", "The selected project does not belong to this workspace.", 403)
    for observation in (job.applied or {}).get("reference_observations", []):
        identifier = observation["asset_id"]
        if (
            observation.get("rights") != "authorized_reuse"
            or observation.get("role") != "source"
            or observation.get("mime") != "image/png"
            or (scene_asset_ids is not None and identifier not in scene_asset_ids)
        ):
            continue
        asset = session.get(MediaAsset, identifier)
        if (
            not asset
            or asset.project_id != job.project_id
            or (project is not None and hasattr(project, "workspace_id") and project.workspace_id != job.workspace_id)
            or asset.mime != "image/png"
            or asset.role != "source"
            or asset.rights != "authorized_reuse"
            or asset.sha256 != observation.get("sha256")
        ):
            raise Error("REFERENCE_MEDIA_CHANGED", "The approved project source no longer matches the pinned asset.", 409)
        if asset.size > remaining:
            raise Error("CODING_ASSET_LIMIT", "The selected source images exceed the coding input limit.", 422)
        try:
            path = f"authorized_assets/{UUID(identifier)}.png"
            with artifact_path(conf, f"{job.workspace_id}/{identifier}").open("rb") as stream:
                content = stream.read(remaining + 1)
        except (ValueError, OSError) as exc:
            raise Error("REFERENCE_MEDIA_CHANGED", "The approved project source is unavailable.", 409) from exc
        if len(content) != asset.size or sha256(content).hexdigest() != asset.sha256 or not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise Error("REFERENCE_MEDIA_CHANGED", "The approved project source failed validation.", 409)

        if getattr(asset, "source_type", "upload") == "licensed_catalog":
            prov = (asset.details or {}).get("catalog_provenance") or {}
            if prov.get("verified_upstream") is not True:
                raise Error("REFERENCE_MEDIA_CHANGED", "Reimport the catalog image to verify its upstream license.", 409)
            lic = validate_catalog_license(prov.get("license"))
            entry = {
                "path": path,
                "asset_id": identifier,
                "kind": "image",
                "sha256": asset.sha256,
                "source_sha256": asset.source_sha256,
                "mime": asset.mime,
                "rights": "authorized_reuse",
                "license_basis": "catalog_verified",
                "license": lic["license"],
                "origin": prov.get("catalog_id") or "licensed_catalog",
                "source_url": prov.get("source_url") or "",
                "attribution": prov.get("attribution") or "",
                "allowed_uses": prov.get("allowed_uses") or lic["allowed_uses"],
            }
        else:
            entry = {
                "path": path,
                "asset_id": identifier,
                "kind": "image",
                "sha256": asset.sha256,
                "source_sha256": getattr(asset, "source_sha256", asset.sha256),
                "mime": asset.mime,
                "rights": "authorized_reuse",
                "license_basis": "user_attestation",
                "license": "user_attested_reuse",
                "origin": "project_upload",
                "allowed_uses": ["project_production"],
            }
        files[path] = content
        remaining -= len(content)
        assets.append(entry)
    return {"assets": assets, "files": files} if assets else {}
