"""Bounded local thumbnail checks shared by selection, review and dispatch."""
from hashlib import sha256
from hmac import compare_digest
from io import BytesIO

from PIL import Image

from .contracts import Error
from .storage import artifact_path


def read_cover(config, key, expected):
    if not key or not expected:
        raise Error("MISSING_COVER", "Choose an image for the YouTube master.", 422)
    path = artifact_path(config, key)
    if not path.is_file() or path.stat().st_size > 2_000_000:
        raise Error("INVALID_COVER", "Select a PNG or JPEG cover within 2 MB.", 422)
    data = path.read_bytes()
    if not compare_digest(sha256(data).hexdigest(), expected):
        raise Error("APPROVAL_STALE", "Cover bytes changed after approval.", 409)
    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG"]) as image:
            if image.width * image.height > 16_000_000:
                raise ValueError
            image.verify()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise Error("INVALID_COVER", "Select a valid JPEG or PNG cover.", 422) from None
    return data


def check_source(session, variant, metadata):
    from .db import MediaAsset, Project

    source = metadata.get("campaign_cover_asset")
    if not source:
        return
    asset = session.get(MediaAsset, source)
    project = session.get(Project, asset.project_id) if asset else None
    if (not project or project.is_draft or project.workspace_id != variant.workspace_id
            or asset.rights != "authorized_reuse" or asset.mime not in {"image/png", "image/jpeg"}
            or asset.sha256 != variant.cover_sha256 or variant.cover_storage_key != f"{variant.workspace_id}/{asset.id}"):
        raise Error("APPROVAL_STALE", "Recheck the selected thumbnail and its rights.", 409)
