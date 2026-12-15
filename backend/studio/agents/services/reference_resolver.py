"""Reference resolution and visual payload delivery for the Reference & Continuity Specialist."""

from __future__ import annotations

from typing import Any

from ...db import Job, db
from ...reference_delivery import load_vision_images, reference_delivery_plan
from ..contracts import ReferenceBundle, ReferenceSpec

_ROLE_TO_USAGE = {
    "character": "character_reference",
    "visual": "visual_style_reference",
    "brand": "visual_style_reference",
    "environment": "visual_style_reference",
    "composition": "composition_reference",
    "motion": "motion_reference",
    "rhythm": "timing_reference",
    "atmosphere": "visual_style_reference",
    "source": "source_footage",
}


def resolve_reference_bundle(
    conf,
    *,
    job: Job,
    provider: str,
    model: str | None,
    vision_requested: bool,
    video_frames_requested: bool = False,
    assignments: list[dict[str, Any]] | None = None,
) -> tuple[ReferenceBundle, list[dict[str, str]], list[dict[str, Any]]]:
    """Resolve approved project references into ReferenceSpec objects and actual vision payloads."""
    observations = job.applied.get("reference_observations") or []
    if not observations:
        return ReferenceBundle(references=[], vision_delivered_asset_ids=[]), [], []

    delivery = reference_delivery_plan(
        observations,
        provider,
        model,
        vision_requested,
        assignments or [],
        video_frame_consent=video_frames_requested,
    )
    with db(conf) as session:
        vision_images = load_vision_images(conf, session, job.workspace_id, job.project_id, delivery)

    vision_ids = {img["asset_id"] for img in vision_images}
    delivery_by_id = {entry["asset_id"]: entry for entry in delivery}
    specs: list[ReferenceSpec] = []
    for obs in observations:
        aid = obs["asset_id"]
        facts = obs.get("observed") or {}
        rights = obs.get("rights", "inspiration_only")
        role = obs.get("role", "visual")
        usage_cat = (
            "inspiration_only"
            if rights == "inspiration_only" and role not in _ROLE_TO_USAGE
            else _ROLE_TO_USAGE.get(role, "authorized_reuse" if rights == "authorized_reuse" else "inspiration_only")
        )
        interp = obs.get("interpretation") or {}
        if aid in vision_ids:
            basis = "sampled_video_frames" if delivery_by_id[aid]["representation"] == "video_frames" else "vision_model"
        elif interp.get("decision") == "accepted":
            basis = "operator_interpretation"
        else:
            basis = "measured_metadata_only"

        dims = {}
        if isinstance(facts.get("width"), int) and isinstance(facts.get("height"), int):
            dims = {"width": facts["width"], "height": facts["height"]}

        summary_parts = [f"Role={role}", f"Rights={rights}", f"Format={facts.get('original_format', obs.get('mime', 'unknown'))}"]
        if dims:
            summary_parts.append(f"{dims['width']}x{dims['height']}")
        if facts.get("palette_on_white"):
            summary_parts.append("Palette=" + ",".join(facts["palette_on_white"][:4]))
        if interp.get("note"):
            summary_parts.append(f"Operator note: {interp['note'][:300]}")

        specs.append(
            ReferenceSpec(
                asset_id=aid,
                sha256=obs.get("sha256", ""),
                mime=obs.get("mime", "application/octet-stream"),
                rights=rights,
                usage_category=usage_cat,
                visual_summary="; ".join(summary_parts),
                palette=list(facts.get("palette_on_white") or []),
                dimensions=dims,
                duration_seconds=facts.get("duration_seconds"),
                scene_bindings=list((delivery_by_id.get(aid) or {}).get("scene_ids") or []),
                analysis_basis=basis,
            )
        )

    return ReferenceBundle(references=specs, vision_delivered_asset_ids=sorted(vision_ids)), vision_images, delivery
