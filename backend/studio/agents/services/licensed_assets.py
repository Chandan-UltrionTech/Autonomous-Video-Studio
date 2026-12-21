"""Resolve authorized, normalized project and licensed catalog assets for the coding sandbox."""

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryFile
from uuid import UUID

from ...contracts import Error
from ...db import MediaAsset, Project
from ...storage import artifact_path

MAX_INPUT_BYTES = 384 * 1024


FILE_BUDGET = 24 * 1024**2
FORMATS = {"image/png": ("png", "image"), "audio/wav": ("wav", "audio"), "video/mp4": ("mp4", "video")}


def source_transport(references, provider, *, workspace_files=False):
    required = [r for r in references if r.get("role") == "source" and r.get("rights") == "authorized_reuse"]
    if not required:
        return None
    size = sum(r["bytes"] for r in required)
    if size > FILE_BUDGET or any(r["mime"] not in FORMATS for r in required):
        raise Error("CODING_ASSET_LIMIT", "Choose PNG, WAV or MP4 sources totaling at most 24 MiB.", 422)
    if workspace_files and provider in {"openai_agents", "claude_managed"}:
        return "workspace_files_v1"
    if provider == "claude_managed":
        return "claude_files_v1"
    if size > MAX_INPUT_BYTES or any(r["mime"] != "image/png" for r in required):
        raise Error("CODING_ASSET_LIMIT", "Select Claude Managed for timed or large sources, or reduce PNGs to 384 KiB.", 422)
    return None


@dataclass(frozen=True)
class VerifiedUpload:
    path: Path
    size: int
    digest: str
    mime: str

    @contextmanager
    def open(self):
        with TemporaryFile() as staged:
            checksum = sha256()
            try:
                with self.path.open("rb") as source:
                    header = source.read(12)
                    source.seek(0)
                    while block := source.read(65536):
                        if staged.tell() + len(block) > self.size:
                            raise Error("REFERENCE_MEDIA_CHANGED", "Source grew after selection.", 409)
                        staged.write(block)
                        checksum.update(block)
            except OSError:
                raise Error("REFERENCE_MEDIA_CHANGED", "Unable to stage the authorized source.", 409) from None
            valid = {"image/png": header.startswith(b"\x89PNG\r\n\x1a\n"),
                     "audio/wav": header[:4] == b"RIFF" and header[8:] == b"WAVE",
                     "video/mp4": header[4:8] == b"ftyp"}
            if staged.tell() != self.size or checksum.hexdigest() != self.digest or not valid.get(self.mime):
                raise Error("REFERENCE_MEDIA_CHANGED", "Source failed integrity verification.", 409)
            staged.seek(0)
            yield staged


def licensed_coding_assets(conf, session, job, *, scene_asset_ids=None, workspace_files=False):
    assets, files = [], {}
    streamed = workspace_files or (job.applied or {}).get("source_transport") == "claude_files_v1"
    remaining = FILE_BUDGET if streamed else MAX_INPUT_BYTES
    project = session.get(Project, job.project_id) if getattr(job, "project_id", None) else None
    if project is not None and hasattr(project, "workspace_id") and project.workspace_id != job.workspace_id:
        raise Error("REFERENCE_MEDIA_CHANGED", "The selected project does not belong to this workspace.", 403)
    for observation in (job.applied or {}).get("reference_observations", []):
        identifier = observation["asset_id"]
        if (
            observation.get("rights") != "authorized_reuse"
            or observation.get("role") != "source"
            or (not streamed and observation.get("mime") != "image/png")
            or (scene_asset_ids is not None and identifier not in scene_asset_ids)
        ):
            continue
        asset = session.get(MediaAsset, identifier)
        if (
            not asset
            or asset.project_id != job.project_id
            or (project is not None and hasattr(project, "workspace_id") and project.workspace_id != job.workspace_id)
            or asset.mime != observation.get("mime") or asset.mime not in FORMATS
            or asset.role != "source"
            or asset.rights != "authorized_reuse"
            or asset.sha256 != observation.get("sha256")
        ):
            raise Error("REFERENCE_MEDIA_CHANGED", "The approved project source no longer matches the pinned asset.", 409)
        if asset.size > remaining:
            raise Error("CODING_ASSET_LIMIT", "The selected source images exceed the coding input limit.", 422)
        extension, kind = FORMATS[asset.mime]
        path = f"authorized_assets/{UUID(identifier)}.{extension}"
        upload = VerifiedUpload(artifact_path(conf, f"{job.workspace_id}/{identifier}"), asset.size, asset.sha256, asset.mime)
        with upload.open() as verified:
            content = upload if streamed else verified.read()

        if getattr(asset, "source_type", "upload") == "licensed_catalog":
            prov = (asset.details or {}).get("catalog_provenance") or {}
            if prov.get("verified_upstream") is not True:
                raise Error("REFERENCE_MEDIA_CHANGED", "Reimport the catalog image to verify its upstream license.", 409)
            from ...licensed_catalog import validate_catalog_license

            lic = validate_catalog_license(prov.get("license"))
            entry = {
                "path": path,
                "asset_id": identifier,
                "kind": kind,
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
                "kind": kind,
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
        remaining -= asset.size
        assets.append(entry)
    return {"assets": assets, "files": files} if assets else {}
