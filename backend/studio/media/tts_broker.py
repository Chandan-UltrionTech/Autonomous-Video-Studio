"""Trusted backend speech synthesis broker (never exposes API keys to Stage 2 sandboxes)."""

from __future__ import annotations

import hashlib
import re
import wave
from pathlib import Path

import httpx

from .audio import LANGUAGE_ALIASES, pronounce, run_local, speak, speech_engine
from .composition import text_value

OPENAI_VOICES = ("alloy", "ash", "ballad", "coral", "echo", "fable", "onyx", "nova", "sage", "shimmer", "verse")
STYLE_VOICE_DEFAULTS = {
    "mascot": "nova",
    "comics": "onyx",
    "doodle": "fable",
    "motion_graphics": "alloy",
    "animated_documentary": "sage",
    "custom": "nova",
}


def _select_openai_voice(requested: str | None, style_id: str) -> str:
    if requested:
        candidate = requested.strip().lower()
        if candidate in OPENAI_VOICES:
            return candidate
        if "female" in candidate:
            return "nova"
        if "male" in candidate:
            return "onyx"
    return STYLE_VOICE_DEFAULTS.get(style_id, "nova")


def _voice_instructions(spec: dict, scene: dict) -> str:
    style = spec.get("style_id", "educational")
    genre = spec.get("genre", "educational")
    audio_plan = spec.get("audio_plan") or {}
    tone = f"Narrate clearly and expressively for a {genre} {style.replace('_', ' ')} short-form video."
    if scene.get("purpose"):
        tone += f" Scene intent: {text_value(scene['purpose'], 120)}."
    if audio_plan.get("voice_id") and audio_plan["voice_id"] not in {"system", "auto", "default"}:
        tone += f" Voice direction: {text_value(str(audio_plan['voice_id']), 80)}."
    return tone


def _openai_tts(api_key: str, text: str, voice: str, instructions: str, dest_wav: Path) -> None:
    with httpx.Client(timeout=httpx.Timeout(45, connect=10), follow_redirects=False, trust_env=False) as client:
        response = client.post(
            "https://api.openai.com/v1/audio/speech",
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": "gpt-4o-mini-tts",
                "voice": voice,
                "input": text,
                "instructions": instructions,
                "response_format": "wav",
            },
        )
        if not response.is_success or len(response.content) <= 44:
            raise RuntimeError(f"OpenAI TTS returned HTTP {response.status_code}")
        dest_wav.write_bytes(response.content)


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
            "48000",
            "-ac",
            "1",
            str(dest),
        ],
        timeout=30,
    )
    if res.returncode or not dest.is_file():
        raise RuntimeError("FFmpeg WAV normalization failed")
    return _wav_duration(dest)


def _file_sha(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def synthesize_narration_stems(
    spec: dict,
    work_dir: Path,
    *,
    narration_enabled: bool = True,
    requested_voice_id: str | None = None,
    openai_api_key: str | None = None,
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

    api_key = openai_api_key
    audio_plan = spec.get("audio_plan") or {}
    pronunciations = audio_plan.get("pronunciations") or {}
    raw_language = str(spec.get("language", "en")).lower()
    language = LANGUAGE_ALIASES.get(raw_language, raw_language)
    voice_choice = requested_voice_id or audio_plan.get("voice_id")
    if voice_choice in {"system", "system-female", "system-male"}:
        api_key = None
    openai_voice = _select_openai_voice(voice_choice, spec.get("style_id", "motion_graphics"))

    assets: list[dict] = []
    used_engine = None
    fallback_notice = None
    fallback_used = False

    for idx, scene in enumerate(spec.get("scenes", []), start=1):
        scene_id = scene["id"]
        safe_name = re.sub(r"[^A-Za-z0-9_-]", "_", scene_id)
        narration = text_value(scene.get("narration", ""), 2400)
        if not narration:
            continue
        spoken_text = pronounce(narration, pronunciations)
        raw_wav = raw_dir / f"{safe_name}.wav"
        final_wav = audio_dir / f"narration_{idx:02d}_{safe_name}.wav"
        slot = max(0.5, float(scene["end_seconds"]) - float(scene["start_seconds"]))

        synthesized = False
        if api_key:
            try:
                _openai_tts(api_key, spoken_text, openai_voice, _voice_instructions(spec, scene), raw_wav)
                duration = _normalize_wav(raw_wav, final_wav, max_seconds=slot)
                used_engine = f"openai_tts:gpt-4o-mini-tts:{openai_voice}"
                origin = "openai_tts:gpt-4o-mini-tts"
                license_note = "OpenAI API generated narration audio; commercial API terms apply."
                synthesized = True
            except Exception as exc:
                fallback_notice = f"OpenAI TTS unavailable ({type(exc).__name__}); fell back to local speech engine."

        if not synthesized:
            fallback_used = True
            engine = speech_engine()
            if not engine or not re.fullmatch(r"[a-z]{2,3}(?:-[a-z0-9]{2,8}){0,2}", language):
                raise ValueError("No authorized TTS provider or local fallback speech engine is available.")
            sys_voice = voice_choice if voice_choice in {"system", "system-female", "system-male"} else "system"
            voice_name = speak(spoken_text, raw_dir, raw_wav, language, sys_voice, engine)
            duration = _normalize_wav(raw_wav, final_wav, max_seconds=slot)
            used_engine = f"fallback_{engine}:{voice_name}"
            origin = f"fallback_system_tts:{engine}"
            license_note = "Fallback local system speech; confirm distribution rights."

        assets.append(
            {
                "path": f"assets/audio/{final_wav.name}",
                "kind": "narration",
                "scene_id": scene_id,
                "start_seconds": scene["start_seconds"],
                "end_seconds": scene["end_seconds"],
                "slot_seconds": round(slot, 3),
                "duration_seconds": duration,
                "sha256": _file_sha(final_wav),
                "bytes": final_wav.stat().st_size,
                "voice": openai_voice if synthesized else sys_voice,
                "transcript": narration,
                "origin": origin,
                "license": license_note,
            }
        )

    return {
        "schema_version": "1.0.0",
        "narration_enabled": True,
        "tts_provider": used_engine or "none",
        "fallback_used": fallback_used,
        "fallback_notice": fallback_notice,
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
                }
                for s in spec.get("scenes", [])
            ],
        },
    }
