"""Storyboard / Visual Direction Agent and canonical VideoSpec/director_brief translator."""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from ...contracts import CREATIVE_DIRECTION_VERSION, Error, digest
from ...db import Job
from ...media.composition import frame_index
from ...story import director_brief, validate
from ..contracts import ContinuityBible, CreativeBible, EvidenceLedger, Screenplay, ShotPlan, ShotSpec
from ..events import emit_graph_event
from ..runtime import AgentRuntime
from ..services.artifact_store import save_creative_artifact


def _storyboard_schema(*, multi_shot: bool = False, allow_silent_scenes: bool = False) -> dict[str, Any]:
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["shots", "suggested_title", "suggested_caption"],
        "properties": {
            "suggested_title": {"type": "string", "minLength": 1, "maxLength": 100},
            "suggested_caption": {"type": "string", "minLength": 1, "maxLength": 2200},
            "shots": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "scene_id",
                        "visual_direction",
                        "camera",
                        "composition",
                        "animation",
                        "transition",
                        "caption_text",
                        "sfx",
                        "music_cue",
                    ],
                    "properties": {
                        "scene_id": {"type": "string", "minLength": 1},
                        "visual_direction": {"type": "string", "minLength": 10},
                        "camera": {"type": "string", "minLength": 3},
                        "composition": {"type": "string", "minLength": 5},
                        "animation": {"type": "string", "minLength": 5},
                        "transition": {"type": "string", "minLength": 2},
                        "caption_text": {"type": "string", "minLength": 0 if allow_silent_scenes else 1},
                        "sfx": {"type": "array", "items": {"type": "string"}},
                        "music_cue": {"type": "string", "minLength": 2},
                    },
                },
            },
        },
    }
    if multi_shot:
        fields = schema["properties"]["shots"]["items"]
        fields["properties"]["duration_frames"] = {"type": "integer"}
        fields["required"].append("duration_frames")
    return schema


def _shot_partitions(raw_shots, start: int, end: int):
    span = end - start
    durations = [shot.get("duration_frames") for shot in raw_shots]
    # Historical saved single-shot output can omit the new timing field.
    if len(raw_shots) == 1 and durations == [None]:
        durations = [span]
    if any(type(duration) is not int or duration <= 0 for duration in durations) or not durations or span < len(durations):
        raise Error("SPEC_INVALID", "Shot durations must be positive and cover the exact scene interval.", 422)
    total = sum(durations)
    if total != span:
        # Deterministically reconcile minor LLM frame-arithmetic drift (e.g. off-by-1 rounding)
        # so valid multi-shot plans preserve relative pacing and sum exactly to the scene span.
        scaled = [max(1, int(round(d * span / total))) for d in durations]
        diff = span - sum(scaled)
        if diff > 0:
            order = sorted(range(len(scaled)), key=lambda i: scaled[i], reverse=True)
            for idx in range(diff):
                scaled[order[idx % len(order)]] += 1
        elif diff < 0:
            for _ in range(-diff):
                candidate = max((i for i, v in enumerate(scaled) if v > 1), key=lambda i: scaled[i])
                scaled[candidate] -= 1
        durations = scaled
    for raw, duration in zip(raw_shots, durations, strict=True):
        yield raw, start, duration
        start += duration


def shot_direction(shot: ShotSpec, *, origin_frame: int = 0) -> str:
    start = shot.start_frame - origin_frame
    return (
        f"{shot.shot_id} ({shot.scene_id}, frames {start} to {start + shot.duration_frames} exclusive): "
        f"{shot.visual_direction} | camera={shot.camera} | composition={shot.composition} | "
        f"animation={shot.animation} | outgoing transition={shot.transition} | "
        f"caption={shot.caption_text} | effects={', '.join(shot.sfx)} | music={shot.music_cue}"
    )


def translate_to_video_spec_and_brief(
    *,
    job: Job,
    creative_bible: CreativeBible,
    ledger: EvidenceLedger,
    continuity: ContinuityBible,
    screenplay: Screenplay,
    shot_plan: ShotPlan,
    suggested_title: str,
    suggested_caption: str,
) -> tuple[dict[str, Any], str]:
    """Translate multi-agent production artifacts into canonical VideoSpec 1.0.0 and director_brief.md."""
    config = job.config or {}
    render = job.applied.get("render") or {"width": 720, "height": 1280, "fps": 24}
    fixed = {
        "schema_version": "1.0.0",
        "job_id": job.id,
        "topic": job.topic or creative_bible.title,
        "genre": config.get("genre") or "educational",
        "style_id": config.get("style_id") or "motion_graphics",
        "language": config.get("language") or "en",
        "duration_target_seconds": config.get("target_duration_seconds") or 30,
        "format": {key: int(render[key]) for key in ("width", "height", "fps")},
    }
    shots_by_scene = defaultdict(list)
    for shot in shot_plan.shots:
        shots_by_scene[shot.scene_id].append(shot)
    spec_scenes = []
    for sc in screenplay.scenes:
        shots = shots_by_scene[sc.id]
        shot = shots[0]
        multi_shot = len(shots) > 1
        spec_scenes.append(
            {
                "id": sc.id,
                "start_seconds": sc.start_seconds,
                "end_seconds": sc.end_seconds,
                "purpose": sc.purpose,
                "visual_direction": " ".join(shot_direction(s) for s in shots) if multi_shot else (
                    f"{shot.visual_direction} [Composition: {shot.composition}]"
                ),
                "narration": sc.narration,
                "camera": shot.camera,
                "animation": shot.animation,
                "transition": shots[-1].transition,
                "sfx": [cue for s in shots for cue in s.sfx],
                "music_cue": shot.music_cue,
                "caption_text": sc.narration if multi_shot or sc.dialogue else shot.caption_text,
                **({"dialogue": [turn.model_dump(mode="json") for turn in sc.dialogue]} if sc.dialogue else {}),
                "source_claim_ids": sc.source_claim_ids,
            }
        )

    raw_spec = {
        **fixed,
        "title": screenplay.title,
        "hook": screenplay.hook,
        "story_beats": screenplay.story_beats,
        "scenes": spec_scenes,
        "source_claims": [
            {"id": c.id, "claim": c.claim, "source_urls": c.source_urls, "confidence": c.confidence}
            for c in ledger.claims
        ],
        "audio_plan": {
            "voice_id": config.get("voice_id") or "alloy",
            "music_rights_profile": "original_synth" if render.get("music", "auto") != "off" else "none",
        },
        "publishing": {
            "requires_human_approval": True,
            "suggested_title": suggested_title[:100],
            "suggested_caption": suggested_caption[:2200],
        },
    }
    facts_dict = {"topic": ledger.topic, "sources": ledger.sources}
    fiction = job.applied.get("evidence_policy") in {"fiction", "supplied_script"}
    allow_silent_scenes = job.applied.get("creative_direction_version") == CREATIVE_DIRECTION_VERSION
    validated_spec = validate(raw_spec, facts_dict, fixed, evidence_required=not fiction,
                              allow_silent_scenes=allow_silent_scenes, narration_expected=render.get("narration", True))

    authored_sections = [
        f"# Creative Direction Bible: {creative_bible.title}",
        *(["- This project depicts an original fictional story. Avoid presenting invented events as factual."] if fiction else []),
        f"- Audience: {creative_bible.audience}",
        f"- Main Message: {creative_bible.main_message}",
        f"- Visual Language: {creative_bible.visual_language}",
        f"- Color Palette: {', '.join(creative_bible.color_palette)}",
        f"- Typography: {creative_bible.typography_direction}",
        f"- Audio Identity: {creative_bible.audio_identity}",
        "",
        "## Continuity Invariants",
        *[f"- {inv}" for inv in continuity.global_invariants],
        *[f"- Entity '{e.name}' ({e.kind}): {', '.join(e.visual_invariants)}" for e in continuity.entities],
        "",
        "## Integer-Frame Shot Plan",
        f"- Resolution: {shot_plan.width}x{shot_plan.height} @ {shot_plan.fps} fps ({shot_plan.total_frames} total frames)",
        *[
            f"- {shot_direction(s)}" if job.applied.get("storyboard_wire_version") == "2.0" else
            f"- {s.shot_id} ({s.scene_id}, frames {s.start_frame}..{s.start_frame + s.duration_frames}): "
            f"camera={s.camera} | composition={s.composition} | animation={s.animation}"
            for s in shot_plan.shots
        ],
        "",
        "## Scene Reference Assignments",
        *[f"- {s.scene_id}: {', '.join(s.reference_asset_ids)}" for s in shot_plan.shots if s.reference_asset_ids],
    ]
    full_brief = director_brief(validated_spec, facts_dict, authored_brief="\n".join(authored_sections))
    return validated_spec, full_brief


def run_storyboard(
    conf,
    *,
    runtime: AgentRuntime,
    job: Job,
    creative_bible: CreativeBible,
    creative_bible_id: str,
    ledger: EvidenceLedger,
    continuity: ContinuityBible,
    continuity_bible_id: str,
    screenplay: Screenplay,
    screenplay_id: str,
    model_policy: dict[str, Any],
    reference_asset_ids_by_scene: dict[str, list[str]] | None = None,
    review_id: str | None = None, script_review: dict | None = None,
) -> tuple[str, ShotPlan, dict[str, Any], str, dict[str, Any]]:
    """Generate integer-frame ShotPlan and translate into canonical VideoSpec & director_brief.md."""
    config = job.config or {}
    render = job.applied.get("render") or {"width": 720, "height": 1280, "fps": 24}
    fps = int(render.get("fps") or 24)
    width = int(render.get("width") or 720)
    height = int(render.get("height") or 1280)
    total_frames = max(1, frame_index(float(screenplay.duration_target_seconds), fps))
    multi_shot = job.applied.get("storyboard_wire_version") == "2.0"
    intervals = {}
    for index, scene in enumerate(screenplay.scenes):
        start = frame_index(scene.start_seconds, fps)
        end = total_frames if index == len(screenplay.scenes) - 1 else frame_index(scene.end_seconds, fps)
        intervals[scene.id] = (start, end)
    shot_instruction = (
        "Provide one to four ordered shots per scene, with exact positive duration_frames summing to each "
        "scene's frame interval. Use multiple shots when an angle change or insert serves the story. Specify "
        if multi_shot else "Provide one shot entry for every scene ID in `screenplay.scenes` with "
    )
    creative_direction = ""
    allow_silent_scenes = job.applied.get("creative_direction_version") == CREATIVE_DIRECTION_VERSION
    if allow_silent_scenes:
        creative_direction = (
            "For each shot specify what the viewer sees first, what changes in frame, and what motivates the next cut. "
            "Hold a frame for a meaningful reaction, visual inference, or listening beat. "
            "Use a cut, insert, or change of distance to reveal information that the current shot cannot show. "
            "Write motion in terms the coding agent can implement, with subject movement and its effect on the frame. "
            "Stage a legible focal point behind the captions, and choose a timed audio cue or intentional silence where it serves the beat.\n"
            "Use empty caption_text for scenes without spoken words.\n"
        )

    prompt = (
        "You are the STORYBOARD / VISUAL DIRECTION AGENT for Autonomous Video Studio.\n"
        "Convert the Screenplay and ContinuityBible into exact per-scene visual production shots.\n"
        + shot_instruction
        + "vivid visual_direction, "
        "camera movement, scene composition, animation mechanics, transitions, captions, music_cue, and timed sfx cues.\n"
        + creative_direction
        + "STORYBOARD CONTEXT:\n"
        + json.dumps(
            {
                "creative_bible": creative_bible.model_dump(mode="json"),
                "continuity_bible": continuity.model_dump(mode="json"),
                "screenplay": screenplay.model_dump(mode="json"),
                **({"advisory_script_review": script_review} if script_review else {}),
                "reference_asset_ids_by_scene": reference_asset_ids_by_scene or {},
                "creative_plan_feedback": (job.applied.get("creative_plan") or {}).get("feedback"),
                "format": {"width": width, "height": height, "fps": fps},
                **({"scene_frame_intervals": intervals} if multi_shot else {}),
            },
            ensure_ascii=False,
        )
    )
    agent_run_id, raw_sb, model_metadata = runtime.invoke_structured_specialist(
        role="storyboard",
        node_name="storyboard_planning",
        policy=model_policy,
        prompt=prompt,
        output_schema=_storyboard_schema(multi_shot=multi_shot, allow_silent_scenes=allow_silent_scenes),
        tool_name="write_shot_plan",
        style_id=config.get("style_id"),
        requested_skill_ids=config.get("skill_ids"),
        input_hashes={"screenplay": digest(screenplay.model_dump(mode="json")),
                      **({"script_review": digest(script_review)} if script_review else {})},
        max_output_tokens=min(int(job.applied.get("max_output_tokens", 8000)), 8000),
    )

    by_scene = defaultdict(list)
    for raw in raw_sb["shots"]:
        by_scene[raw["scene_id"]].append(raw)
    limit = 4 if multi_shot else 1
    if set(by_scene) != set(intervals) or any(len(items) > limit for items in by_scene.values()):
        raise Error("SPEC_INVALID", f"The storyboard must contain between one and {limit} shots per screenplay scene.", 422)
    shots: list[ShotSpec] = []
    for sc in screenplay.scenes:
        start, end = intervals[sc.id]
        ref_ids = (reference_asset_ids_by_scene or {}).get(sc.id, [])
        for s_raw, sf, dur_f in _shot_partitions(by_scene[sc.id], start, end):
            shots.append(
                ShotSpec(
                    shot_id=f"shot-{len(shots) + 1}",
                    scene_id=sc.id,
                    start_frame=sf,
                    duration_frames=dur_f,
                    visual_direction=s_raw.get("visual_direction") or sc.purpose,
                    camera=s_raw.get("camera") or "slow push-in",
                    composition=s_raw.get("composition") or "centered focal subject with clear bottom caption band",
                    animation=s_raw.get("animation") or "smooth deterministic keyframe motion",
                    transition=s_raw.get("transition") or "crossfade",
                    caption_text=s_raw.get("caption_text") or sc.narration[:140],
                    audio_cue=s_raw.get("music_cue") or "ambient underscore",
                    sfx=list(s_raw.get("sfx") or []),
                    music_cue=s_raw.get("music_cue") or "subtle pulsing bed",
                    reference_asset_ids=ref_ids,
                    dependencies=[screenplay_id, continuity_bible_id],
                )
            )

    shot_plan = ShotPlan(fps=fps, width=width, height=height, total_frames=total_frames, shots=shots)
    artifact = save_creative_artifact(
        conf,
        workspace_id=job.workspace_id,
        project_id=job.project_id,
        job_id=job.id,
        production_run_id=runtime.production_run_id,
        agent_run_id=agent_run_id,
        artifact_type="shot_plan",
        payload=shot_plan.model_dump(mode="json"),
        producer_agent="storyboard",
        upstream_dependencies=[
            (creative_bible_id, "creative_direction"),
            (continuity_bible_id, "continuity"),
            (screenplay_id, "screenplay"),
            *([(review_id, "script_review")] if review_id else []),
        ],
    )

    spec, brief = translate_to_video_spec_and_brief(
        job=job,
        creative_bible=creative_bible,
        ledger=ledger,
        continuity=continuity,
        screenplay=screenplay,
        shot_plan=shot_plan,
        suggested_title=raw_sb.get("suggested_title") or screenplay.title,
        suggested_caption=raw_sb.get("suggested_caption") or screenplay.hook,
    )
    emit_graph_event(
        conf,
        job_id=job.id,
        production_run_id=runtime.production_run_id,
        agent_run_id=agent_run_id,
        stage="storyboard",
        display_title="Storyboard and Shot Plan completed",
        summary=f"Locked {len(shots)} integer-frame shots ({total_frames} frames @ {fps}fps).",
    )
    return artifact.id, shot_plan, spec, brief, model_metadata
