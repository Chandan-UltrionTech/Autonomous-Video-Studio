"""Deterministic and structured Creative Quality Assurance evaluator."""

from __future__ import annotations

from typing import Any


def evaluate_creative_qa(
    *,
    technical_qa: dict[str, Any],
    spec: dict[str, Any] | None = None,
    timeline: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Produce a structured creative & readability QA report with explicit subjective uncertainty."""
    findings: list[dict[str, Any]] = []
    repair_suggestions: list[dict[str, Any]] = []

    analysis = technical_qa.get("analysis") or {}
    ffprobe = technical_qa.get("ffprobe") or {}
    duration = float(ffprobe.get("format", {}).get("duration") or 0.0)
    black = analysis.get("black_intervals_seconds") or []
    silence = analysis.get("silent_intervals_seconds") or []
    peak_db = analysis.get("max_volume_dbfs")

    if black:
        findings.append({
            "dimension": "visual_continuity",
            "status": "warning",
            "basis": "measured",
            "detail": f"Detected {len(black)} dark/black interval(s) totaling {round(sum(black), 2)}s.",
        })

    if duration > 0 and silence and sum(silence) > duration * 0.55:
        findings.append({
            "dimension": "narration_pacing",
            "status": "warning",
            "basis": "measured",
            "detail": f"Extended silence ({round(sum(silence), 2)}s of {round(duration, 2)}s).",
        })
        repair_suggestions.append({
            "op": "replace_narration",
            "reason": "Fill extended silence with balanced narration.",
            "instruction": "Tighten narration pacing so each scene has audible commentary.",
        })

    if peak_db is not None and peak_db > -0.2:
        findings.append({
            "dimension": "audio_headroom",
            "status": "warning",
            "basis": "measured",
            "detail": f"Audio peak ({peak_db} dBFS) approaches clipping.",
        })
        repair_suggestions.append({
            "op": "change_volume",
            "reason": "Reduce mix gain to prevent clipping.",
            "instruction": "Lower music volume slightly for cleaner headroom.",
        })

    # Caption readability & density check
    if timeline:
        cues = (timeline.get("captions") or {}).get("cues") or []
        font_size = int((timeline.get("captions") or {}).get("font_size") or 30)
        long_cues = [c for c in cues if len(str(c.get("text") or "")) > 54]
        if cues and font_size < 28:
            findings.append({
                "dimension": "typography_readability",
                "status": "warning",
                "basis": "measured",
                "detail": f"Caption font size ({font_size}px) may be small on mobile portrait screens.",
            })
            repair_suggestions.append({
                "op": "update_caption",
                "reason": "Increase caption readability for portrait playback.",
                "instruction": "Make the captions larger for mobile readability.",
            })
        if long_cues:
            findings.append({
                "dimension": "caption_density",
                "status": "warning",
                "basis": "measured",
                "detail": f"{len(long_cues)} caption cue(s) exceed 54 characters.",
            })

        v_track = next((t for t in timeline.get("tracks", []) if t["kind"] == "video"), None)
        if v_track and len(v_track.get("clips", [])) >= 2 and not any(
            tr.get("kind") != "cut" for tr in timeline.get("transitions", [])
        ):
            findings.append({
                "dimension": "editing_observation",
                "status": "info",
                "basis": "measured",
                "detail": "The timeline uses hard cuts between video clips.",
            })

    # Scene purpose & hook check from VideoSpec
    scenes = (spec or {}).get("scenes") or []
    hook = (spec or {}).get("hook") or ""
    if scenes and not hook:
        findings.append({
            "dimension": "hook_presence",
            "status": "warning",
            "basis": "measured",
            "detail": "VideoSpec is missing an explicit opening hook.",
        })

    subjective_dimensions = {
        "hook_effectiveness": {"status": "requires_human_review", "uncertainty": "subjective"},
        "story_coherence": {"status": "requires_human_review", "uncertainty": "subjective"},
        "character_consistency": {"status": "requires_human_review", "uncertainty": "subjective"},
        "composition_balance": {"status": "requires_human_review", "uncertainty": "subjective"},
        "motion_quality": {"status": "requires_human_review", "uncertainty": "subjective"},
    }

    return {
        "schema_version": "1.0.0",
        "technical_passed": bool(technical_qa.get("passed")),
        "measured_findings": findings,
        "subjective_dimensions": subjective_dimensions,
        "repair_suggestions": repair_suggestions,
        "note": "Measured media metrics are deterministic; creative quality judgments preserve human review uncertainty.",
    }


def build_scene_provenance(
    *,
    spec: dict[str, Any] | None,
    research: dict[str, Any] | None,
    manifest: dict[str, Any] | None = None,
    asset_inventory: dict[str, Any] | None = None,
    creative_qa_report: dict[str, Any] | None = None,
    technical_qa: dict[str, Any] | None = None,
    reference_delivery: dict[str, Any] | None = None,
    creative_artifacts: list[dict[str, Any]] | None = None,
    repair_history: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Trace every scene from research claims -> storyboard/brief -> source code -> audio stems -> rendered frames -> QA."""
    spec_data = spec or {}
    res_data = research or {}
    sources_by_url = {s.get("url"): s for s in (res_data.get("sources") or []) if isinstance(s, dict) and s.get("url")}
    claims_by_id = {c.get("id"): c for c in (spec_data.get("source_claims") or []) if isinstance(c, dict) and c.get("id")}
    stems_by_scene: dict[str, list[dict[str, Any]]] = {}
    for item in (asset_inventory or {}).get("assets") or []:
        sid = item.get("scene_id")
        if sid:
            stems_by_scene.setdefault(sid, []).append({
                "path": item.get("path"),
                "sha256": item.get("sha256"),
                "provider_id": item.get("provider_id"),
                "model_id": item.get("model_id"),
                "voice_id": item.get("voice_id") or item.get("voice"),
                "duration_seconds": item.get("duration_seconds"),
                "audio_qa": item.get("audio_qa"),
            })
    source_files = [
        {"path": f.get("path"), "sha256": f.get("sha256"), "purpose": f.get("purpose")}
        for f in (manifest or {}).get("generated_source_files") or []
        if isinstance(f, dict)
    ]
    ref_assets = []
    for key in ("creative", "coding"):
        for entry in ((reference_delivery or {}).get(key) or {}).get("assets") or []:
            if isinstance(entry, dict):
                ref_assets.append(entry)
    artifacts_by_scene: dict[str, list[dict[str, Any]]] = {}
    for art in creative_artifacts or []:
        sid = art.get("scene_id")
        if sid:
            artifacts_by_scene.setdefault(sid, []).append({
                "id": art.get("id"),
                "artifact_type": art.get("artifact_type"),
                "content_hash": art.get("content_hash"),
                "producer_agent": art.get("producer_agent"),
            })
    creative_findings = (creative_qa_report or {}).get("measured_findings") or []
    tech_errors = (technical_qa or {}).get("errors") or []
    out: list[dict[str, Any]] = []
    for scene in spec_data.get("scenes") or []:
        sid = scene.get("id")
        claim_ids = list(scene.get("source_claim_ids") or [])
        urls = list(dict.fromkeys(u for cid in claim_ids for u in (claims_by_id.get(cid) or {}).get("source_urls") or []))
        matched_refs = [a for a in ref_assets if not a.get("scene_ids") or sid in a.get("scene_ids", [])]
        scene_sources = [f for f in source_files if sid and sid.lower() in str(f.get("path") or "").lower()]
        out.append({
            "scene_id": sid,
            "purpose": scene.get("purpose"),
            "visual_direction": scene.get("visual_direction"),
            "camera": scene.get("camera"),
            "animation": scene.get("animation"),
            "transition": scene.get("transition"),
            "research_claim_ids": claim_ids,
            "research_sources": [
                {"url": u, "publisher": (sources_by_url.get(u) or {}).get("publisher"), "title": (sources_by_url.get(u) or {}).get("title")}
                for u in urls
            ],
            "creative_artifacts": artifacts_by_scene.get(sid, []),
            "reference_assets": [
                {"asset_id": r.get("asset_id"), "role": r.get("role"), "reason": r.get("reason")}
                for r in matched_refs
            ],
            "licensed_assets": [
                {
                    k: a[k]
                    for k in ("asset_id", "path", "sha256", "source_sha256", "license", "origin", "source_url", "attribution", "allowed_uses", "license_basis")
                    if a.get(k) not in (None, "")
                }
                for a in (asset_inventory or {}).get("licensed_assets") or []
            ],
            "source_files": scene_sources or source_files,
            "audio_stems": stems_by_scene.get(sid, []),
            "rendered_frames": {
                "start_seconds": scene.get("start_seconds"),
                "end_seconds": scene.get("end_seconds"),
                "rendered_mp4_passed": bool((technical_qa or {}).get("passed")),
            },
            "qa": {
                "technical_errors": tech_errors,
                "creative_findings": creative_findings,
                "repairs": [r for r in (repair_history or []) if r.get("scene_id") in (None, sid)],
            },
        })
    return out

