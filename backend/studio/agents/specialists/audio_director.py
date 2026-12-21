"""Audio Director specialist integrating structured audio plans with the existing speech broker."""

from __future__ import annotations

import time
from functools import partial
from pathlib import Path
from typing import Any

from ...connections import resolve
from ...contracts import Error, canonical, digest
from ...db import Job, Usage, db
from ...media.tts_broker import synthesize_narration_stems
from ...providers.http import ProviderError
from ...providers.speech_base import VoiceConfiguration
from ...providers.speech_registry import get_speech_adapter, resolve_speech_credentials, safe_speech_error_status
from ...speech_service import checkpoint_narration_inventory, validate_custom_voice_access
from ..contracts import AudioPlan, CreativeBible, Screenplay, ShotPlan
from ..events import emit_graph_event
from ..runtime import AgentRuntime
from ..services.artifact_store import save_creative_artifact
from ..services.speech_checkpoint import checkpoint_speech


def _openai_tts_key(conf, workspace_id: str) -> str | None:
    try:
        with db(conf) as session:
            _, _, creds = resolve(session, conf, workspace_id, {"provider": "openai"}, "research")
            return creds.get("api_key")
    except Error:
        return None


def run_audio_director(
    conf,
    *,
    runtime: AgentRuntime,
    job: Job,
    creative_bible: CreativeBible,
    screenplay: Screenplay,
    shot_plan: ShotPlan,
    screenplay_id: str,
    shot_plan_id: str,
    stems_root: Path,
    attempt_ref: str,
    target_scene_ids: list[str] | None = None,
    existing_inventory: dict | None = None,
) -> tuple[str, AudioPlan, dict[str, Any]]:
    """Plan narration/SFX/music cues and synthesize stems via the trusted speech broker."""
    started = time.monotonic()
    agent_run_id = runtime.start_agent_run(
        "audio_director",
        node_name="audio_direction",
        input_hashes={
            "screenplay": digest(screenplay.model_dump(mode="json")),
            "shot_plan": digest(shot_plan.model_dump(mode="json")),
        },
    )

    spec = job.spec or {}
    render_cfg = job.applied.get("render") or {}
    narration_enabled = bool(render_cfg.get("narration", True))
    voice_sel = job.applied.get("voice_selection") or {}
    raw_cfg = voice_sel.get("voice_config")
    speaker_cast = voice_sel.get("speaker_cast") or {}
    effective_cfg = VoiceConfiguration.model_validate(raw_cfg) if raw_cfg else None
    voice_id = (effective_cfg.voice_id if effective_cfg else None) or (job.config or {}).get("voice_id") or "alloy"

    def _dialogue_offsets(scene_start: float, scene_end: float, turns: list) -> list[dict[str, Any]]:
        if not turns:
            return []
        span = max(0.2, float(scene_end) - float(scene_start))
        word_counts = [max(1, len(turn.text.split())) for turn in turns]
        total_words = sum(word_counts)
        cursor = float(scene_start)
        entries: list[dict[str, Any]] = []
        for idx, (turn, words) in enumerate(zip(turns, word_counts)):
            share = span * (words / total_words)
            end_t = float(scene_end) if idx == len(turns) - 1 else round(cursor + share, 3)
            entries.append({
                "turn_index": idx,
                "speaker_id": turn.speaker_id,
                "direction": turn.direction,
                "word_count": len(turn.text.split()),
                "start_offset_seconds": round(cursor, 3),
                "end_offset_seconds": round(end_t, 3),
                "estimated_seconds": round(max(0.2, len(turn.text.split()) / 2.4), 3),
            })
            cursor = end_t
        return entries

    narration_segments = []
    for sc in screenplay.scenes:
        window = max(0.2, float(sc.end_seconds) - float(sc.start_seconds))
        words = len(sc.narration.split())
        est_secs = round(words / 2.4, 3) if words else 0.0
        narration_segments.append({
            "scene_id": sc.id,
            "start_seconds": sc.start_seconds,
            "end_seconds": sc.end_seconds,
            "target_duration_seconds": round(window, 3),
            "estimated_spoken_seconds": est_secs,
            "fits_window": est_secs <= window * 1.15,
            "speaker_id": sc.speaker_id or "narrator",
            "emotional_tone": sc.emotional_tone,
            "word_count": words,
            **({"speech": "planned" if narration_enabled and words else "absent"}
               if job.applied.get("creative_direction_version") else {}),
            **({"cast_turns": _dialogue_offsets(sc.start_seconds, sc.end_seconds, sc.dialogue)} if sc.dialogue else {}),
        })
    sfx_cues = [
        {"scene_id": shot.scene_id, "shot_id": shot.shot_id, "start_frame": shot.start_frame, "cue": cue}
        for shot in shot_plan.shots
        for cue in shot.sfx
    ]
    music_transitions = [
        {"scene_id": shot.scene_id, "shot_id": shot.shot_id, "start_frame": shot.start_frame,
         "music_cue": shot.music_cue, "transition": shot.transition}
        for shot in shot_plan.shots
    ]

    audio_plan = AudioPlan(
        voice_id=voice_id,
        music_rights_profile="original_synth" if render_cfg.get("music", "auto") != "off" else "none",
        pronunciations=dict(effective_cfg.pronunciations) if effective_cfg and effective_cfg.pronunciations else {},
        narration_segments=narration_segments,
        sfx_cues=sfx_cues,
        music_transitions=music_transitions,
        ambient_beds=[creative_bible.audio_identity] if creative_bible.audio_identity else [],
    )

    tts_key = _openai_tts_key(conf, job.workspace_id)
    speech_checkpoint = partial(checkpoint_speech, runtime, attempt_ref)
    failed_speech_usage: list[dict[str, Any]] = []
    try:
        if effective_cfg or speaker_cast:
            with db(conf) as session:
                def _speech_resolver(pid: str):
                    _, _, c, _ = resolve_speech_credentials(session, conf, job.workspace_id, pid)
                    return get_speech_adapter(pid), c

                def _custom_validator(pid: str, vid: str):
                    validate_custom_voice_access(session, job.workspace_id, job.project_id, pid, vid)

                def _usage_recorder(entry: dict):
                    if entry.get("failed_paid_attempt") and entry.get("error_code") in {
                        "AUTH_REQUIRED", "API_PERMISSION_DENIED", "PAYMENT_REQUIRED", "RATE_LIMITED",
                    }:
                        failed_speech_usage.append(entry)

                inventory = synthesize_narration_stems(
                    spec,
                    stems_root,
                    targeted_scene_ids=set(target_scene_ids) if target_scene_ids else None,
                    existing_inventory=existing_inventory,
                    narration_enabled=narration_enabled,
                    requested_voice_id=voice_id,
                    openai_api_key=tts_key,
                    voice_config=effective_cfg,
                    speaker_cast=speaker_cast,
                    speech_resolver=_speech_resolver,
                    custom_voice_validator=_custom_validator,
                    speech_checkpoint=speech_checkpoint,
                    usage_recorder=_usage_recorder,
                    attempt=job.attempt or 1,
                )
        else:
            inventory = synthesize_narration_stems(
                spec,
                stems_root,
                targeted_scene_ids=set(target_scene_ids) if target_scene_ids else None,
                existing_inventory=existing_inventory,
                narration_enabled=narration_enabled,
                requested_voice_id=voice_id,
                openai_api_key=tts_key,
                speech_checkpoint=speech_checkpoint,
                attempt=job.attempt or 1,
            )
    except (ProviderError, Error) as err:
        if failed_speech_usage:
            with db(conf, write=True) as u_sess:
                for fu in failed_speech_usage:
                    u_sess.add(
                        Usage(
                            workspace_id=job.workspace_id,
                            project_id=job.project_id,
                            job_id=job.id,
                            stage="narration",
                            provider=fu.get("provider_id") or "speech",
                            model=fu.get("model_id"),
                            amount=None,
                            basis="unavailable",
                            metrics=fu | {"production_run_id": runtime.production_run_id},
                        )
                    )
        runtime.finish_agent_run(
            agent_run_id,
            status="failed",
            tool_calls=["speech_broker"],
            latency_ms=int((time.monotonic() - started) * 1000),
            error={"code": err.code, "message": str(err)},
        )
        if isinstance(err, Error):
            raise
        raise Error(err.code, str(err), safe_speech_error_status(err), err.retriable) from None

    if (job.config.get("execution") or {}).get("graph_version") == "3.0.0":
        import hashlib

        from ...media.audio_timeline import SAMPLE_RATE, AudioTimeline, Cue, speech_span
        from ...media.catalog_audio import acquire_stems

        inventory["catalog_stems"] = acquire_stems(conf, job, stems_root)
        inventory["sfx_anchors"] = [
            {"scene_id": cue["scene_id"], "expected": cue["start_frame"] / shot_plan.fps}
            for cue in sfx_cues
        ]

        cues = []
        total = round(float(spec["duration_target_seconds"]) * SAMPLE_RATE)
        for index, asset in enumerate(inventory.get("assets", [])):
            if asset.get("kind") != "narration":
                continue
            path = (stems_root / asset["path"]).resolve()
            if not path.is_relative_to(stems_root.resolve()):
                raise Error("AUDIO_INVALID", "Speech stem escaped the broker directory.", 422)
            span = asset["speech_span"] = speech_span(path)
            if not span["voiced"]:
                raise Error("AUDIO_INVALID", "Requested narration contains no audible speech.", 422)
            offset = float(asset["start_seconds"])
            end = min(total, round((offset + span["end_seconds"]) * SAMPLE_RATE))
            cues.append(Cue(id=f"speech-{index}", role="speech", scene_id=asset["scene_id"],
                            speaker=str(asset.get("voice_id") or "narrator"),
                            asset_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                            rights="broker_synthesis", start_sample=round((offset + span["start_seconds"]) * SAMPLE_RATE),
                            end_sample=end))
        for stem in inventory["catalog_stems"]:
            cues.append(Cue(id=stem["role"], role=stem["role"], scene_id="program", start_sample=0,
                            end_sample=total, asset_sha256=stem["sha256"], library_version_id=stem["version_id"],
                            rights=stem["rights"]["license"]))
        timeline = AudioTimeline(total_samples=total, cues=cues)
        inventory.update(audio_timeline=timeline.model_dump(mode="json"), stem_fingerprints=timeline.stem_fingerprints(),
                         stem_mix_version="1.1")

    with db(conf, write=True) as session:
        row = session.get(Job, job.id)
        if row is not None:
            checkpoint_narration_inventory(
                conf, session, row, stems_root, inventory, attempt_ref=attempt_ref, checkpointed_speech=True,
            )

    measured_by_scene = {item["scene_id"]: item for item in inventory.get("assets", []) if item.get("scene_id")}
    overflow_scenes: list[str] = []
    for seg in audio_plan.narration_segments:
        stem = measured_by_scene.get(seg["scene_id"]) or {}
        measured_dur = stem.get("duration_seconds")
        if span := stem.get("speech_span"):
            seg["speech_span"] = span
            measured_dur = span["end_seconds"]
        if measured_dur is not None:
            seg["measured_duration_seconds"] = round(float(measured_dur), 3)
            seg["fits_window"] = float(measured_dur) <= float(seg["target_duration_seconds"]) * 1.15
        if not seg.get("fits_window", True):
            overflow_scenes.append(seg["scene_id"])
    timing_summary = {
        "total_target_seconds": round(sum(seg["target_duration_seconds"] for seg in audio_plan.narration_segments), 3),
        "total_measured_seconds": round(
            sum(float(seg.get("measured_duration_seconds") or seg.get("estimated_spoken_seconds") or 0.0) for seg in audio_plan.narration_segments),
            3,
        ),
        "overflow_scene_ids": overflow_scenes,
        "dialogue_turn_count": sum(len(seg.get("cast_turns") or []) for seg in audio_plan.narration_segments),
    }
    audio_plan = audio_plan.model_copy(update={"timing_summary": timing_summary})
    inventory["timing_summary"] = timing_summary
    if job.applied.get("stem_mix_version"):
        inventory["stem_mix_version"] = job.applied["stem_mix_version"]

    stems_root.parent.mkdir(parents=True, exist_ok=True)
    (stems_root.parent / "asset_inventory.json").write_bytes(canonical(inventory))

    artifact = save_creative_artifact(
        conf,
        workspace_id=job.workspace_id,
        project_id=job.project_id,
        job_id=job.id,
        production_run_id=runtime.production_run_id,
        agent_run_id=agent_run_id,
        artifact_type="audio_plan",
        payload=audio_plan.model_dump(mode="json"),
        producer_agent="audio_director",
        upstream_dependencies=[(screenplay_id, "narration_timing"), (shot_plan_id, "audio_mix")],
    )
    runtime.finish_agent_run(
        agent_run_id,
        status="completed",
        output_artifact_ids=[artifact.id],
        tool_calls=["write_audio_plan", "speech_broker", "audio_qa"],
        usage={
            "tts_provider": inventory.get("tts_provider"),
            "stems": len(inventory.get("assets") or []),
            "target_scene_ids": target_scene_ids or [],
        },
        latency_ms=int((time.monotonic() - started) * 1000),
    )
    emit_graph_event(
        conf,
        job_id=job.id,
        production_run_id=runtime.production_run_id,
        agent_run_id=agent_run_id,
        stage="audio_direction",
        display_title="Audio Direction completed",
        summary=f"Synthesized {len(inventory.get('assets') or [])} narration stems ({inventory.get('tts_provider', 'none')}).",
        notification_kind="narration_ready",
    )
    return artifact.id, audio_plan, inventory
