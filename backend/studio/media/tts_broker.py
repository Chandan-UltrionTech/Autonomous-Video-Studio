"""Trusted backend speech synthesis broker (never exposes API keys to Stage 2 sandboxes)."""

from __future__ import annotations

import hashlib
import re
import wave
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..contracts import Error
from ..providers.http import ProviderError
from ..providers.speech import LEGACY_VOICES, REALTIME_VOICES, OpenAIRealtimeSpeech, SpeechProvider
from ..providers.speech_base import (
    SpeechSynthesisResult,
    VoiceConfiguration,
    interpolated_word_timings,
    normalize_language_code,
)
from ..providers.speech_pricing import estimate_speech_cost
from .audio import LANGUAGE_ALIASES, SAMPLE_RATE, pronounce, run_local, speak, speech_engine
from .audio_qa import analyze_audio_stem, validate_narration_inventory
from .composition import text_value

STYLE_VOICE_DEFAULTS = {
    "mascot": "marin",
    "comics": "cedar",
    "doodle": "ballad",
    "motion_graphics": "alloy",
    "animated_documentary": "sage",
    "custom": "marin",
}


def _select_openai_voice(requested: str | None, style_id: str) -> str:
    if requested:
        candidate = requested.strip().lower()
        candidate = LEGACY_VOICES.get(candidate, candidate)
        if candidate in REALTIME_VOICES:
            return candidate
        if "female" in candidate:
            return "marin"
        if "male" in candidate:
            return "cedar"
    return STYLE_VOICE_DEFAULTS.get(style_id, "marin")


def _voice_instructions(spec: dict, scene: dict, config: VoiceConfiguration | None = None) -> str:
    style = spec.get("style_id", "educational")
    genre = spec.get("genre", "educational")
    audio_plan = spec.get("audio_plan") or {}
    tone = f"Narrate clearly and expressively for a {genre} {style.replace('_', ' ')} short-form video."
    if scene.get("purpose"):
        tone += f" Scene intent: {text_value(scene['purpose'], 120)}."
    if config:
        if config.style:
            tone += f" Style: {text_value(config.style, 60)}."
        if config.emotion:
            tone += f" Emotion: {text_value(config.emotion, 60)}."
        if config.delivery_instructions:
            tone += f" Direction: {text_value(config.delivery_instructions, 160)}."
    elif audio_plan.get("voice_id") and audio_plan["voice_id"] not in {"system", "auto", "default"}:
        tone += f" Voice direction: {text_value(str(audio_plan['voice_id']), 80)}."
    return tone


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as wav:
        return round(wav.getnframes() / float(wav.getframerate()), 4)


def _normalize_wav(src: Path, dest: Path, max_seconds: float | None = None) -> float:
    """Convert synthesized WAV to uniform 48kHz mono PCM WAV, adjusting tempo slightly only if slightly over slot."""
    dur = _wav_duration(src)
    af_filters = ["loudnorm=I=-16:TP=-1.5:LRA=8"]
    if max_seconds and dur > max_seconds * 0.96 and dur <= max_seconds * 1.35:
        tempo = min(1.35, dur / (max_seconds * 0.95))
        af_filters.insert(0, f"atempo={tempo:.4f}")
    res = run_local(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-i",
            str(src),
            "-af",
            ",".join(af_filters),
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "1",
            str(dest),
        ],
        timeout=30,
    )
    if res.returncode or not dest.is_file():
        raise RuntimeError("FFmpeg WAV normalization failed")
    return _wav_duration(dest)


def _concat_wav_segments(segment_paths: list[Path], dest: Path, *, pause_ms: int = 150) -> list[tuple[float, float]]:
    """Concatenate mono WAV segments deterministically with short silence gaps; return (start, end) offsets."""
    offsets: list[tuple[float, float]] = []
    target_rate = 24_000
    gap_frames = int((max(0, pause_ms) / 1000.0) * target_rate)
    gap_bytes = b"\x00\x00" * gap_frames
    cursor_frames = 0

    with wave.open(str(dest), "wb") as out:
        out.setparams((1, 2, target_rate, 0, "NONE", "not compressed"))
        for idx, seg in enumerate(segment_paths):
            norm_seg = seg.with_name(f"{seg.stem}_24k.wav")
            res = run_local(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-y",
                    "-i",
                    str(seg),
                    "-ar",
                    str(target_rate),
                    "-ac",
                    "1",
                    "-sample_fmt",
                    "s16",
                    str(norm_seg),
                ],
                timeout=20,
            )
            if res.returncode or not norm_seg.is_file():
                raise RuntimeError("FFmpeg segment resampling failed")
            with wave.open(str(norm_seg), "rb") as w:
                frames = w.readframes(w.getnframes())
            nframes = len(frames) // 2
            start_s = round(cursor_frames / target_rate, 4)
            end_s = round((cursor_frames + nframes) / target_rate, 4)
            offsets.append((start_s, end_s))
            out.writeframes(frames)
            cursor_frames += nframes
            if idx < len(segment_paths) - 1 and gap_bytes:
                out.writeframes(gap_bytes)
                cursor_frames += gap_frames
    return offsets


def _file_sha(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _coerce_voice_config(raw: VoiceConfiguration | dict | None) -> VoiceConfiguration | None:
    if raw is None:
        return None
    if isinstance(raw, VoiceConfiguration):
        return raw
    return VoiceConfiguration.model_validate(raw)


def _merge_pronunciations(spec: dict, config: VoiceConfiguration | None) -> dict[str, str]:
    merged: dict[str, str] = {}
    audio_plan = spec.get("audio_plan") or {}
    if isinstance(audio_plan.get("pronunciations"), dict):
        merged.update({str(k): str(v) for k, v in audio_plan["pronunciations"].items()})
    if config and config.pronunciations:
        merged.update(config.pronunciations)
    return merged


def _resolve_speaker_config(
    speaker_id: str | None,
    base_config: VoiceConfiguration | None,
    speaker_cast: dict[str, Any] | None,
    default_language: str,
) -> VoiceConfiguration | None:
    if speaker_id and speaker_cast and speaker_id in speaker_cast:
        entry = speaker_cast[speaker_id]
        data = entry.model_dump(mode="json") if hasattr(entry, "model_dump") else dict(entry)
        return VoiceConfiguration(
            provider_id=data["provider_id"],
            model_id=data.get("model_id"),
            voice_id=data["voice_id"],
            language=data.get("language") or default_language,
            style=data.get("style"),
            emotion=data.get("emotion"),
            speaking_rate=data.get("speaking_rate"),
            pitch=data.get("pitch"),
            pronunciations=base_config.pronunciations if base_config else {},
        )
    return base_config


def synthesize_narration_stems(
    spec: dict,
    work_dir: Path,
    *,
    narration_enabled: bool = True,
    requested_voice_id: str | None = None,
    openai_api_key: str | None = None,
    speech_provider: SpeechProvider | None = None,
    voice_config: VoiceConfiguration | dict | None = None,
    speaker_cast: dict[str, Any] | None = None,
    speech_resolver: Callable[[str], tuple[Any, dict[str, Any]]] | None = None,
    custom_voice_validator: Callable[[str, str], None] | None = None,
    budget_guard: Callable[[float, dict[str, Any]], None] | None = None,
    usage_recorder: Callable[[dict[str, Any]], None] | None = None,
    speech_checkpoint: Callable[..., dict[str, Any]] | None = None,
    targeted_scene_ids: set[str] | None = None,
    existing_inventory: dict[str, Any] | None = None,
    attempt: int = 1,
) -> dict:
    """Produce verified narration WAV stems for each scene and build asset_inventory.json."""
    audio_dir = work_dir / "assets" / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = work_dir / "_tts_raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    if not narration_enabled:
        return {
            "schema_version": "1.0.0",
            "narration_enabled": False,
            "tts_provider": "none",
            "assets": [],
            "audio_direction": {
                "music_rights_profile": (spec.get("audio_plan") or {}).get("music_rights_profile", "original"),
                "scenes": [
                    {
                        "scene_id": s["id"],
                        "start_seconds": s["start_seconds"],
                        "end_seconds": s["end_seconds"],
                        "music_cue": s.get("music_cue", ""),
                        "sfx": s.get("sfx", []),
                    }
                    for s in spec.get("scenes", [])
                ],
            },
        }

    cfg = _coerce_voice_config(voice_config)
    audio_plan = spec.get("audio_plan") or {}
    pronunciations = _merge_pronunciations(spec, cfg)
    raw_language = str(cfg.language if cfg else spec.get("language", "en")).lower()
    language = LANGUAGE_ALIASES.get(raw_language, normalize_language_code(raw_language))
    voice_choice = requested_voice_id or (cfg.voice_id if cfg else None) or audio_plan.get("voice_id")

    cast_map: dict[str, Any] = {}
    if isinstance(audio_plan.get("speaker_cast"), dict):
        cast_map.update(audio_plan["speaker_cast"])
    if cfg and cfg.speaker_assignments:
        cast_map.update({k: v.model_dump(mode="json") for k, v in cfg.speaker_assignments.items()})
    if speaker_cast:
        cast_map.update(speaker_cast)

    # Legacy single-provider setup when no explicit VoiceConfiguration or speech_resolver is given.
    legacy_provider = speech_provider
    if cfg is None:
        if voice_choice in {"system", "system-female", "system-male"}:
            legacy_provider = None
        elif legacy_provider is None and openai_api_key:
            voice = _select_openai_voice(voice_choice, spec.get("style_id", "motion_graphics"))
            legacy_provider = OpenAIRealtimeSpeech(openai_api_key, voice)

    existing_by_scene: dict[str, dict[str, Any]] = {}
    if targeted_scene_ids and existing_inventory:
        for item in existing_inventory.get("assets", []):
            if item.get("kind") == "narration" and item.get("scene_id"):
                existing_by_scene[item["scene_id"]] = item

    assets: list[dict] = []
    used_engine = None
    fallback_notice = None
    fallback_used = False

    cumulative_estimated_usd = 0.0

    def synthesize_result(provider, model, destination, inputs, call):
        if speech_checkpoint is None:
            return call()

        def capture():
            payload = asdict(call())
            payload.pop("audio_path")
            return payload

        return SpeechSynthesisResult(
            audio_path=destination, **speech_checkpoint(provider, model, destination, inputs, capture),
        )

    def _guard_and_track(provider_id: str, model_id: str | None, text: str, scene_id: str) -> float:
        nonlocal cumulative_estimated_usd
        est = estimate_speech_cost(provider_id, model_id, text=text)
        est_usd = est.get("estimated_usd")
        step_usd = float(est_usd) if est_usd is not None else 0.0
        if budget_guard:
            budget_guard(
                step_usd,
                {
                    "scene_id": scene_id,
                    "provider_id": provider_id,
                    "model_id": model_id,
                    "estimated_usd": est_usd,
                    "basis": est.get("basis"),
                    "cumulative_estimated_usd": round(cumulative_estimated_usd + step_usd, 6),
                },
            )
        cumulative_estimated_usd = round(cumulative_estimated_usd + step_usd, 6)
        return step_usd

    def _record_actual_delta(est_step_usd: float, actual_cost_usd: float | None) -> None:
        nonlocal cumulative_estimated_usd
        if actual_cost_usd is not None:
            cumulative_estimated_usd = round(max(0.0, cumulative_estimated_usd - est_step_usd + float(actual_cost_usd)), 6)

    def synthesize_segment(
        seg_text: str,
        seg_direction: str,
        seg_raw: Path,
        seg_cfg: VoiceConfiguration | None,
        scene_id: str,
    ) -> SpeechSynthesisResult | None:
        if seg_cfg and speech_resolver:
            if custom_voice_validator:
                custom_voice_validator(seg_cfg.provider_id, seg_cfg.voice_id)
            adapter, creds = speech_resolver(seg_cfg.provider_id)
            est_step = _guard_and_track(seg_cfg.provider_id, seg_cfg.model_id, seg_text, scene_id)
            try:
                res = synthesize_result(
                    seg_cfg.provider_id, seg_cfg.model_id, seg_raw,
                    {"text": seg_text, "direction": seg_direction, "voice": seg_cfg.model_dump(mode="json")},
                    lambda: adapter.synthesize(
                        seg_text, seg_direction, seg_raw, model_id=seg_cfg.model_id,
                        voice_id=seg_cfg.voice_id, config=seg_cfg, credentials=creds,
                    ),
                )
            except (ProviderError, Error) as exc:
                if usage_recorder and seg_cfg.provider_id not in {"local_system", "self_hosted_kokoro", "edge_tts"}:
                    usage_recorder({
                        "provider_id": seg_cfg.provider_id,
                        "model_id": seg_cfg.model_id,
                        "voice_id": seg_cfg.voice_id,
                        "scene_id": scene_id,
                        "attempt": attempt,
                        "characters": len(seg_text),
                        "cost_usd": None,
                        "cost_basis": "unavailable",
                        "failed_paid_attempt": True,
                        "error_code": getattr(exc, "code", "PROVIDER_ERROR"),
                    })
                raise
            _record_actual_delta(est_step, res.cost_usd)
            if usage_recorder:
                usage_recorder({
                    "provider_id": res.provider_id,
                    "model_id": res.model_id,
                    "voice_id": res.voice_id,
                    "scene_id": scene_id,
                    "attempt": attempt,
                    "usage": res.usage,
                    "cost_usd": res.cost_usd,
                    "cost_basis": res.cost_basis,
                    "duration_seconds": res.duration_seconds,
                    "request_id": res.request_id,
                })
            return res
        return None

    for idx, scene in enumerate(spec.get("scenes", []), start=1):
        scene_id = scene["id"]
        safe_name = re.sub(r"[^A-Za-z0-9_-]", "_", scene_id)
        narration = text_value(scene.get("narration", ""), 2400)
        dialogue = scene.get("dialogue") if isinstance(scene.get("dialogue"), list) else None
        if not narration and not dialogue:
            continue

        if targeted_scene_ids is not None and scene_id not in targeted_scene_ids and scene_id in existing_by_scene:
            preserved = dict(existing_by_scene[scene_id])
            if (work_dir / preserved["path"]).is_file():
                assets.append(preserved)
                used_engine = used_engine or f"{preserved.get('origin')}:{preserved.get('voice')}"
                continue

        raw_wav = raw_dir / f"{idx:02d}_{safe_name}.wav"
        final_wav = audio_dir / f"narration_{idx:02d}_{safe_name}.wav"
        slot = max(0.5, float(scene["end_seconds"]) - float(scene["start_seconds"]))

        # Multi-speaker scene synthesis path
        if dialogue and len(dialogue) > 0 and speech_resolver:
            speaker_ids = [str(turn.get("speaker_id") or "narrator") for turn in dialogue]
            unique_speakers = list(dict.fromkeys(speaker_ids))
            speaker_configs = {
                sid: _resolve_speaker_config(sid, cfg, cast_map, language)
                for sid in unique_speakers
            }
            all_gemini = (
                1 <= len(unique_speakers) <= 2
                and all(sc and sc.provider_id == "gemini_tts" for sc in speaker_configs.values())
                and len({sc.model_id for sc in speaker_configs.values() if sc}) <= 1
            )
            if all_gemini:
                first_sc = next(iter(speaker_configs.values()))
                if custom_voice_validator:
                    for sc in speaker_configs.values():
                        if sc:
                            custom_voice_validator(sc.provider_id, sc.voice_id)
                adapter, creds = speech_resolver("gemini_tts")
                lines = [
                    (
                        str(turn.get("speaker_id") or "narrator"),
                        pronounce(text_value(turn.get("text", ""), 1200), pronunciations),
                    )
                    for turn in dialogue
                    if text_value(turn.get("text", ""), 1200)
                ]
                speaker_voices = {sid: sc.voice_id for sid, sc in speaker_configs.items() if sc}
                model_id = first_sc.model_id if first_sc else None
                direction = _voice_instructions(spec, scene, first_sc)
                combined_lines_text = "\n".join(line for _, line in lines)
                est_step = _guard_and_track("gemini_tts", model_id, combined_lines_text, scene_id)
                try:
                    res = synthesize_result(
                        "gemini_tts", model_id, raw_wav,
                        {"text": combined_lines_text, "lines": lines, "voices": speaker_voices, "direction": direction},
                        lambda: adapter.synthesize_multi_speaker(
                            lines, speaker_voices, direction, raw_wav, model_id=model_id, credentials=creds,
                        ),
                    )
                except (ProviderError, Error) as exc:
                    if usage_recorder:
                        usage_recorder({
                            "provider_id": "gemini_tts",
                            "model_id": model_id,
                            "voice_id": "+".join(speaker_voices.values()),
                            "scene_id": scene_id,
                            "attempt": attempt,
                            "characters": len(combined_lines_text),
                            "cost_usd": None,
                            "cost_basis": "unavailable",
                            "failed_paid_attempt": True,
                            "error_code": getattr(exc, "code", "PROVIDER_ERROR"),
                        })
                    raise
                _record_actual_delta(est_step, res.cost_usd)
                duration = _normalize_wav(raw_wav, final_wav, max_seconds=slot)
                word_timings = interpolated_word_timings(res.transcript, duration)
                qa_report = analyze_audio_stem(
                    final_wav, slot_seconds=slot, transcript=res.transcript, word_timings=word_timings
                )
                used_engine = f"{res.origin}:{res.voice_id}"
                if usage_recorder:
                    usage_recorder({
                        "provider_id": res.provider_id,
                        "model_id": res.model_id,
                        "voice_id": res.voice_id,
                        "scene_id": scene_id,
                        "attempt": attempt,
                        "usage": res.usage,
                        "cost_usd": res.cost_usd,
                        "cost_basis": res.cost_basis,
                        "duration_seconds": duration,
                        "request_id": res.request_id,
                    })
                assets.append({
                    "path": f"assets/audio/{final_wav.name}",
                    "kind": "narration",
                    "scene_id": scene_id,
                    "speaker_id": "+".join(unique_speakers),
                    "start_seconds": scene["start_seconds"],
                    "end_seconds": scene["end_seconds"],
                    "slot_seconds": round(slot, 3),
                    "duration_seconds": duration,
                    "sample_rate": SAMPLE_RATE,
                    "channels": 1,
                    "codec": "pcm_s16le",
                    "sha256": _file_sha(final_wav),
                    "bytes": final_wav.stat().st_size,
                    "provider_id": res.provider_id,
                    "model_id": res.model_id,
                    "voice": res.voice_id,
                    "voice_id": res.voice_id,
                    "voice_config_snapshot": first_sc.model_dump(mode="json") if first_sc else None,
                    "speaker_cast_snapshot": {
                        sid: (sc.model_dump(mode="json") if sc else None)
                        for sid, sc in speaker_configs.items()
                    },
                    "transcript": res.transcript,
                    "word_timings": word_timings,
                    "timing_source": res.timing_source,
                    "usage": res.usage,
                    "cost_usd": res.cost_usd,
                    "cost_basis": res.cost_basis,
                    "attempt": attempt,
                    "generation_status": "completed",
                    "audio_qa": qa_report,
                    "origin": res.origin,
                    "license": res.license_note,
                })
                continue

            # Deterministic multi-segment synthesis and concatenation across heterogeneous voices/providers
            seg_paths: list[Path] = []
            seg_results: list[SpeechSynthesisResult] = []
            seg_texts: list[str] = []
            for t_idx, turn in enumerate(dialogue, start=1):
                turn_text = text_value(turn.get("text", ""), 1200)
                if not turn_text:
                    continue
                sid = str(turn.get("speaker_id") or "narrator")
                turn_cfg = speaker_configs.get(sid) or cfg
                if turn_cfg is None:
                    raise Error("VOICE_CONFIG_REQUIRED", f"Assign a speech provider and voice for speaker '{sid}'.", 422)
                seg_spoken = pronounce(turn_text, pronunciations)
                seg_wav = raw_dir / f"{idx:02d}_{safe_name}_seg{t_idx}.wav"
                seg_res = synthesize_segment(
                    seg_spoken,
                    turn.get("direction") or _voice_instructions(spec, scene, turn_cfg),
                    seg_wav,
                    turn_cfg,
                    scene_id,
                )
                if seg_res is None:
                    raise Error("AUTH_REQUIRED", f"Unable to synthesize speaker '{sid}'.", 503)
                seg_paths.append(seg_wav)
                seg_results.append(seg_res)
                seg_texts.append(turn_text)
            if seg_paths:
                pause_ms = cfg.pause_ms if cfg and cfg.pause_ms is not None else 150
                seg_offsets = _concat_wav_segments(seg_paths, raw_wav, pause_ms=pause_ms)
                duration = _normalize_wav(raw_wav, final_wav, max_seconds=slot)
                combined_transcript = " ".join(seg_texts)
                combined_timings: list[dict[str, Any]] = []
                for seg_res, (off_start, _off_end) in zip(seg_results, seg_offsets):
                    for wt in seg_res.word_timings:
                        combined_timings.append({
                            **wt,
                            "start_seconds": round(wt["start_seconds"] + off_start, 4),
                            "end_seconds": round(wt["end_seconds"] + off_start, 4),
                        })
                if not combined_timings:
                    combined_timings = interpolated_word_timings(combined_transcript, duration)
                total_cost = sum(r.cost_usd for r in seg_results if r.cost_usd is not None)
                has_any_cost = any(r.cost_usd is not None for r in seg_results)
                all_have_cost = all(r.cost_usd is not None for r in seg_results)
                cost_basis = "observed" if all_have_cost else ("estimated" if has_any_cost else "unavailable")
                primary = seg_results[0]
                qa_report = analyze_audio_stem(
                    final_wav, slot_seconds=slot, transcript=combined_transcript, word_timings=combined_timings
                )
                used_engine = f"{primary.origin}:{primary.voice_id}"
                assets.append({
                    "path": f"assets/audio/{final_wav.name}",
                    "kind": "narration",
                    "scene_id": scene_id,
                    "speaker_id": "+".join(unique_speakers),
                    "start_seconds": scene["start_seconds"],
                    "end_seconds": scene["end_seconds"],
                    "slot_seconds": round(slot, 3),
                    "duration_seconds": duration,
                    "sample_rate": SAMPLE_RATE,
                    "channels": 1,
                    "codec": "pcm_s16le",
                    "sha256": _file_sha(final_wav),
                    "bytes": final_wav.stat().st_size,
                    "provider_id": primary.provider_id,
                    "model_id": primary.model_id,
                    "voice": "+".join(dict.fromkeys(r.voice_id for r in seg_results)),
                    "voice_id": "+".join(dict.fromkeys(r.voice_id for r in seg_results)),
                    "voice_config_snapshot": cfg.model_dump(mode="json") if cfg else None,
                    "transcript": combined_transcript,
                    "word_timings": combined_timings,
                    "timing_source": "provider_alignment" if all(r.timing_source == "provider_alignment" for r in seg_results) else "interpolated_fallback",
                    "usage": {
                        "characters": sum(r.usage.get("characters", 0) for r in seg_results),
                        "segments": len(seg_results),
                    },
                    "cost_usd": round(total_cost, 6) if has_any_cost else None,
                    "cost_basis": cost_basis,
                    "attempt": attempt,
                    "generation_status": "completed",
                    "audio_qa": qa_report,
                    "origin": primary.origin,
                    "license": primary.license_note,
                })
                continue

        # Single-speaker scene path (or speaker_id mapped in cast_map)
        scene_speaker = scene.get("speaker_id") or "narrator"
        effective_cfg = _resolve_speaker_config(scene_speaker, cfg, cast_map, language)
        spoken_text = pronounce(narration, pronunciations)

        if effective_cfg and speech_resolver:
            synth_res = synthesize_segment(
                spoken_text,
                _voice_instructions(spec, scene, effective_cfg),
                raw_wav,
                effective_cfg,
                scene_id,
            )
            assert synth_res is not None
            duration = _normalize_wav(raw_wav, final_wav, max_seconds=slot)
            scale = (duration / synth_res.duration_seconds) if synth_res.duration_seconds > 0 else 1.0
            scaled_timings = [
                {
                    **wt,
                    "start_seconds": round(float(wt["start_seconds"]) * scale, 4),
                    "end_seconds": round(float(wt["end_seconds"]) * scale, 4),
                }
                for wt in synth_res.word_timings
            ] or interpolated_word_timings(narration, duration)
            qa_report = analyze_audio_stem(
                final_wav, slot_seconds=slot, transcript=narration, word_timings=scaled_timings
            )
            used_engine = f"{synth_res.origin}:{synth_res.voice_id}"
            assets.append({
                "path": f"assets/audio/{final_wav.name}",
                "kind": "narration",
                "scene_id": scene_id,
                "speaker_id": scene_speaker,
                "start_seconds": scene["start_seconds"],
                "end_seconds": scene["end_seconds"],
                "slot_seconds": round(slot, 3),
                "duration_seconds": duration,
                "sample_rate": SAMPLE_RATE,
                "channels": 1,
                "codec": "pcm_s16le",
                "sha256": _file_sha(final_wav),
                "bytes": final_wav.stat().st_size,
                "provider_id": synth_res.provider_id,
                "model_id": synth_res.model_id,
                "voice": synth_res.voice_id,
                "voice_id": synth_res.voice_id,
                "voice_config_snapshot": effective_cfg.model_dump(mode="json"),
                "transcript": narration,
                "word_timings": scaled_timings,
                "timing_source": synth_res.timing_source,
                "usage": synth_res.usage,
                "cost_usd": synth_res.cost_usd,
                "cost_basis": synth_res.cost_basis,
                "attempt": attempt,
                "generation_status": "completed",
                "audio_qa": qa_report,
                "origin": synth_res.origin,
                "license": synth_res.license_note,
            })
            continue

        # Legacy speech_provider / local fallback path (preserves 100% existing behavior)
        synthesized = False
        if legacy_provider:
            try:
                direction = _voice_instructions(spec, scene)
                if isinstance(legacy_provider, OpenAIRealtimeSpeech):
                    _guard_and_track("openai_realtime", legacy_provider.model, spoken_text, scene_id)
                if speech_checkpoint and isinstance(legacy_provider, OpenAIRealtimeSpeech):
                    def capture_usage():
                        legacy_provider.synthesize(spoken_text, direction, raw_wav)
                        return legacy_provider.last_usage

                    saved_usage = speech_checkpoint(
                        "openai_realtime", legacy_provider.model, raw_wav,
                        {"text": spoken_text, "direction": direction, "voice": legacy_provider.voice}, capture_usage,
                    )
                    object.__setattr__(legacy_provider, "last_usage", saved_usage)
                else:
                    legacy_provider.synthesize(spoken_text, direction, raw_wav)
                duration = _normalize_wav(raw_wav, final_wav, max_seconds=slot)
                voice = legacy_provider.voice
                origin = legacy_provider.origin
                used_engine = f"{origin}:{voice}"
                license_note = legacy_provider.license_note
                synthesized = True
            except Exception as exc:
                if isinstance(exc, Error) and exc.code in {"QUOTA_EXCEEDED", "STUDIO_PAUSED", "REMOTE_SUBMISSION_UNKNOWN", "PRICING_UNVERIFIED"}:
                    raise
                if speech_checkpoint and isinstance(exc, (Error, ProviderError)):
                    raise
                fallback_notice = f"Cloud speech unavailable ({type(exc).__name__}); fell back to local speech engine."

        if not synthesized:
            fallback_used = True
            engine = speech_engine()
            if not engine or not re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{2,8}){0,2}", language):
                raise ValueError("No authorized TTS provider or local fallback speech engine is available.")
            voice = voice_choice if voice_choice in {"system", "system-female", "system-male"} else "system"
            voice_name = speak(spoken_text, raw_dir, raw_wav, language, voice, engine)
            duration = _normalize_wav(raw_wav, final_wav, max_seconds=slot)
            used_engine = f"fallback_{engine}:{voice_name}"
            origin = f"fallback_system_tts:{engine}"
            license_note = "Fallback local system speech; confirm distribution rights."

        timings = interpolated_word_timings(narration, duration)
        qa_report = analyze_audio_stem(final_wav, slot_seconds=slot, transcript=narration, word_timings=timings)
        provider_id_val = "openai_realtime" if origin.startswith("openai_realtime:") else ("local_system" if origin.startswith("fallback_system_tts:") else origin.split(":", 1)[0])
        model_id_val = origin.split(":", 1)[1] if ":" in origin else None
        legacy_usage = getattr(legacy_provider, "last_usage", {}) if synthesized else {}
        assets.append(
            {
                "path": f"assets/audio/{final_wav.name}",
                "kind": "narration",
                "scene_id": scene_id,
                "speaker_id": scene_speaker,
                "start_seconds": scene["start_seconds"],
                "end_seconds": scene["end_seconds"],
                "slot_seconds": round(slot, 3),
                "duration_seconds": duration,
                "sample_rate": SAMPLE_RATE,
                "channels": 1,
                "codec": "pcm_s16le",
                "sha256": _file_sha(final_wav),
                "bytes": final_wav.stat().st_size,
                "provider_id": provider_id_val,
                "model_id": model_id_val,
                "voice": voice,
                "voice_id": voice,
                "transcript": narration,
                "word_timings": timings,
                "timing_source": "interpolated_fallback",
                "usage": dict(legacy_usage) | {"characters": len(narration), "audio_seconds": duration},
                "cost_basis": "unavailable",
                "attempt": attempt,
                "generation_status": "completed",
                "audio_qa": qa_report,
                "origin": origin,
                "license": license_note,
            }
        )

    inventory = {
        "schema_version": "1.0.0",
        "narration_enabled": True,
        "tts_provider": used_engine or "none",
        "fallback_used": fallback_used,
        "fallback_notice": fallback_notice,
        "voice_config_snapshot": cfg.model_dump(mode="json") if cfg else None,
        "speaker_cast_snapshot": cast_map or None,
        "assets": assets,
        "audio_direction": {
            "music_rights_profile": audio_plan.get("music_rights_profile", "original"),
            "scenes": [
                {
                    "scene_id": s["id"],
                    "start_seconds": s["start_seconds"],
                    "end_seconds": s["end_seconds"],
                    "music_cue": s.get("music_cue", ""),
                    "sfx": s.get("sfx", []),
                    "speaker_id": s.get("speaker_id") or "narrator",
                }
                for s in spec.get("scenes", [])
            ],
        },
    }
    inventory["audio_qa"] = validate_narration_inventory(inventory, spec, work_dir)
    return inventory
