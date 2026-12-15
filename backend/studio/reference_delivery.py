"""Resolve media for the narrowly supported, explicitly opted-in creative vision path."""

from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from .contracts import Error
from .db import MediaAsset
from .media.project_python import run_project_python
from .storage import artifact_path

_OPENAI_IMAGE_MODELS = {"gpt-5.4-mini", "gpt-5.4-mini-2026-03-17"}
_MAX_IMAGES = 4
_MAX_BYTES = 2 * 1024**2
_MAX_VIDEO_BYTES = 32 * 1024**2
VISION_TOKENS_PER_IMAGE = 4096


def reference_delivery_plan(observations, provider, model, consent, assignments=(), *, video_frame_consent=False):
    output = []
    image_count = 0
    for reference in observations:
        facts = reference.get("observed") or {}
        video = reference.get("mime") == "video/mp4"
        sampled_video = video and 3 <= len(facts.get("representative_seconds") or []) <= 6
        representation = "video_frames" if sampled_video else "image"
        if not (video_frame_consent if video else consent):
            reason = "vision_not_requested"
        elif reference.get("mime") != "image/png" and not sampled_video:
            reason = "media_analysis_is_text_only"
        elif provider != "openai" or model not in _OPENAI_IMAGE_MODELS:
            reason = "vision_model_unsupported"
        elif (
            image_count >= _MAX_IMAGES
            or (sampled_video and reference.get("bytes", _MAX_VIDEO_BYTES + 1) > _MAX_VIDEO_BYTES)
            or (not sampled_video and (
                reference.get("bytes", _MAX_BYTES + 1) > _MAX_BYTES
                or max(facts.get("width", 0), facts.get("height", 0)) > 1024
            ))
        ):
            reason = "vision_payload_limit"
        else:
            reason = None
            image_count += 1
        output.append({
            "asset_id": reference["asset_id"],
            "sha256": reference.get("sha256"),
            "role": reference.get("role"),
            "rights": reference.get("rights"),
            "scene_ids": [item["scene_id"] for item in assignments if reference["asset_id"] in item["asset_ids"]],
            "representation": "text_observations" if reason else representation,
            **({"sample_seconds": facts["representative_seconds"]} if sampled_video and not reason else {}),
            "reason": reason,
        })
    return output


def _video_contact_sheet(content: bytes, sample_seconds):
    trusted_script = Path(__file__).parent / "media" / "inspect_reference_av.py"
    with TemporaryDirectory(prefix="avs-reference-frames-") as temporary:
        root = Path(temporary)
        project = root / "input"
        project.mkdir()
        script = project / trusted_script.name
        copyfile(trusted_script, script)
        (project / "reference.mp4").write_bytes(content)
        output = root / "contact.png"
        run_project_python(
            project, script, ["contact_sheet", "reference.mp4", "/job/output/contact.png", *map(str, sample_seconds)],
            {"contact.png": output}, timeout=36,
        )
        with output.open("rb") as stream:
            return stream.read(_MAX_BYTES + 1)


def load_vision_images(conf, session, workspace_id, project_id, delivery):
    images = []
    for entry in delivery:
        representation = entry["representation"]
        if representation not in {"image", "video_frames"}:
            continue
        video = representation == "video_frames"
        expected_mime = "video/mp4" if video else "image/png"
        input_limit = _MAX_VIDEO_BYTES if video else _MAX_BYTES
        asset = session.get(MediaAsset, entry["asset_id"])
        if (
            asset is None or asset.project_id != project_id or asset.mime != expected_mime
            or asset.sha256 != entry["sha256"]
        ):
            raise Error("REFERENCE_MEDIA_CHANGED", "An authorized reference is no longer available for vision.", 409)
        try:
            with artifact_path(conf, f"{workspace_id}/{asset.id}").open("rb") as stream:
                content = stream.read(input_limit + 1)
        except OSError:
            raise Error("REFERENCE_MEDIA_CHANGED", "The normalized reference is no longer available.", 409) from None
        if len(content) > input_limit or sha256(content).hexdigest() != entry["sha256"]:
            raise Error("REFERENCE_MEDIA_CHANGED", "The normalized reference failed its integrity check.", 409)
        if video:
            try:
                content = _video_contact_sheet(content, entry["sample_seconds"])
            except Error as error:
                if error.code != "RUNTIME_NOT_READY":
                    raise
                entry["representation"], entry["reason"] = "text_observations", "video_frame_runtime_unavailable"
                entry.pop("sample_seconds", None)
                continue
        if len(content) > _MAX_BYTES or not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise Error("REFERENCE_MEDIA_CHANGED", "The visual reference payload failed its format check.", 409)
        images.append({
            "asset_id": asset.id, "image_url": f"data:image/png;base64,{b64encode(content).decode('ascii')}",
            **({"description": (
                f"{len(entry['sample_seconds'])} timestamped frames sampled from this video, "
                "ordered left to right, then top to bottom."
            )} if video else {}),
        })
    return images
