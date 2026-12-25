"""Microsoft Edge neural TTS adapter (edge-tts) — zero-cost neural voice synthesis."""

from __future__ import annotations

import asyncio
import math
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from .http import ProviderError
from .speech_base import (
    MAX_AUDITION_TEXT_CHARS,
    SpeechAuditionResult,
    SpeechModelInfo,
    SpeechSynthesisResult,
    VoiceConfiguration,
    VoiceIdentity,
    interpolated_word_timings,
    normalize_language_code,
    wav_metadata,
)

EDGE_TTS_MODEL_ID = "edge-tts"
DEFAULT_EDGE_VOICE = "en-IN-NeerjaExpressiveNeural"

CURATED_EDGE_VOICES: tuple[dict[str, Any], ...] = (
    {"id": "en-IN-NeerjaExpressiveNeural", "name": "Neerja Expressive (India, Female)", "lang": "en-IN", "gender": "Female"},
    {"id": "en-IN-NeerjaNeural", "name": "Neerja (India, Female)", "lang": "en-IN", "gender": "Female"},
    {"id": "en-IN-PrabhatNeural", "name": "Prabhat (India, Male)", "lang": "en-IN", "gender": "Male"},
    {"id": "en-US-AndrewMultilingualNeural", "name": "Andrew Multilingual (US, Male)", "lang": "en-US", "gender": "Male"},
    {"id": "en-US-AvaMultilingualNeural", "name": "Ava Multilingual (US, Female)", "lang": "en-US", "gender": "Female"},
    {"id": "en-US-AriaNeural", "name": "Aria (US, Female)", "lang": "en-US", "gender": "Female"},
    {"id": "en-US-GuyNeural", "name": "Guy (US, Male)", "lang": "en-US", "gender": "Male"},
    {"id": "en-GB-SoniaNeural", "name": "Sonia (UK, Female)", "lang": "en-GB", "gender": "Female"},
    {"id": "en-GB-RyanNeural", "name": "Ryan (UK, Male)", "lang": "en-GB", "gender": "Male"},
    {"id": "hi-IN-SwaraNeural", "name": "Swara (Hindi, Female)", "lang": "hi-IN", "gender": "Female"},
    {"id": "hi-IN-MadhurNeural", "name": "Madhur (Hindi, Male)", "lang": "hi-IN", "gender": "Male"},
)

_VOICE_IDS = {v["id"] for v in CURATED_EDGE_VOICES}
_EDGE_MODEL = SpeechModelInfo(
    model_id=EDGE_TTS_MODEL_ID,
    name="Edge Neural TTS (Free)",
    provider_id="edge_tts",
    languages=("en", "en-IN", "en-US", "en-GB", "hi", "hi-IN"),
    synthesis_modes=("file",),
    supports_delivery_controls=("speaking_rate", "pitch"),
    supported_output_formats=("wav_48k_mono", "wav_24k_mono"),
    max_input_chars=5000,
)


def _edge_tts_installed() -> bool:
    try:
        import edge_tts  # noqa: F401
        return True
    except ImportError:
        return False


def _format_rate(speaking_rate: float | None) -> str:
    if speaking_rate is None or not math.isfinite(speaking_rate):
        return "+0%"
    pct = max(-50, min(100, round((speaking_rate - 1.0) * 100)))
    return f"{pct:+d}%"


def _format_pitch(pitch: float | None) -> str:
    if pitch is None or not math.isfinite(pitch):
        return "+0Hz"
    hz = max(-50, min(50, round(pitch)))
    return f"{hz:+d}Hz"


def _synthesize_mp3(
    text: str,
    voice_id: str,
    mp3_path: Path,
    *,
    rate: str = "+0%",
    pitch: str = "+0Hz",
) -> list[dict[str, Any]]:
    import edge_tts

    async def _run() -> list[dict[str, Any]]:
        communicate = edge_tts.Communicate(text, voice_id, rate=rate, pitch=pitch)
        timings: list[dict[str, Any]] = []
        with mp3_path.open("wb") as handle:
            async for chunk in communicate.stream():
                kind = chunk.get("type")
                if kind == "audio":
                    handle.write(chunk["data"])
                elif kind == "WordBoundary":
                    offset_s = float(chunk.get("offset", 0)) / 10_000_000.0
                    dur_s = float(chunk.get("duration", 0)) / 10_000_000.0
                    word = str(chunk.get("text") or "").strip()
                    if word:
                        timings.append(
                            {
                                "word": word,
                                "start_seconds": round(offset_s, 4),
                                "end_seconds": round(offset_s + max(0.01, dur_s), 4),
                            }
                        )
        return timings

    return asyncio.run(asyncio.wait_for(_run(), timeout=90))


def _mp3_to_wav(mp3_path: Path, wav_path: Path, *, sample_rate: int = 48000) -> None:
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(mp3_path),
            "-ar",
            str(sample_rate),
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(wav_path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0 or not wav_path.is_file() or wav_path.stat().st_size == 0:
        raise ProviderError(
            f"ffmpeg failed converting Edge TTS audio: {proc.stderr.strip()[:240] or 'empty output'}",
            "PROVIDER_UNAVAILABLE",
        )


class EdgeTTSAdapter:
    """Adapter for Microsoft Edge neural TTS via the `edge-tts` library (zero API cost)."""

    provider_id = "edge_tts"
    label = "Edge TTS (Neural Free)"
    auth_type = "none"
    documentation_url = "https://github.com/rany2/edge-tts"

    def capabilities(self) -> dict[str, Any]:
        installed = _edge_tts_installed()
        return {
            "provider_id": self.provider_id,
            "stage": "speech",
            "label": self.label,
            "auth_type": self.auth_type,
            "documentation_url": self.documentation_url,
            "supports": {
                "file_generation": installed,
                "streaming": False,
                "multi_speaker": False,
                "pronunciation_dictionary": False,
                "pronunciation_inline": False,
                "ssml": False,
                "delivery_controls": ["speaking_rate", "pitch"],
                "voice_design": False,
                "custom_voices": False,
                "word_timing": True,
                "free_preview": True,
                "paid_preview": False,
                "output_formats": ["wav_48k_mono", "wav_24k_mono"],
                "languages": ["en", "en-IN", "en-US", "en-GB", "hi", "hi-IN"],
            },
            "limits": {
                "default_model": EDGE_TTS_MODEL_ID,
                "default_voice": DEFAULT_EDGE_VOICE,
                "max_input_chars": 5000,
                "distribution_note": "Uses Microsoft Edge Read Aloud neural voices via edge-tts; verify service terms before commercial distribution.",
            },
        }

    def list_models(self, credentials: dict[str, Any]) -> list[SpeechModelInfo]:
        return [_EDGE_MODEL] if _edge_tts_installed() else []

    def describe_model(self, model_id: str, credentials: dict[str, Any]) -> SpeechModelInfo:
        if not _edge_tts_installed():
            raise ProviderError("The edge-tts package is not installed in this environment.", "MODEL_UNAVAILABLE")
        return _EDGE_MODEL

    def list_voices(
        self,
        credentials: dict[str, Any],
        *,
        model_id: str | None = None,
        language: str | None = None,
        query: str | None = None,
    ) -> list[VoiceIdentity]:
        if not _edge_tts_installed():
            return []
        norm_lang = normalize_language_code(language).lower() if language else None
        base_lang = norm_lang.split("-")[0] if norm_lang else None
        q = query.strip().lower() if query else None
        result: list[VoiceIdentity] = []
        for entry in CURATED_EDGE_VOICES:
            v_lang = entry["lang"].lower()
            v_base = v_lang.split("-")[0]
            if norm_lang and norm_lang not in {v_lang, v_base} and base_lang != v_base:
                continue
            haystack = f"{entry['id']} {entry['name']} {entry['lang']} {entry['gender']}".lower()
            if q and q not in haystack:
                continue
            result.append(
                VoiceIdentity(
                    provider_id=self.provider_id,
                    voice_id=entry["id"],
                    name=entry["name"],
                    compatible_models=(EDGE_TTS_MODEL_ID,),
                    languages=(entry["lang"], v_base),
                    locales=(entry["lang"],),
                    is_custom=False,
                    preview_available=True,
                    verified_metadata={"neural": True, "edge_tts": True, "gender": entry["gender"], "accent": entry["lang"]},
                    source="edge_tts_curated",
                )
            )
        return result

    def get_voice(self, voice_id: str, credentials: dict[str, Any]) -> VoiceIdentity:
        for voice in self.list_voices(credentials):
            if voice.voice_id == voice_id:
                return voice
        # Allow any valid Edge Neural short name even outside the curated list.
        if voice_id and "-" in voice_id and voice_id.endswith("Neural"):
            parts = voice_id.split("-")
            lang = f"{parts[0]}-{parts[1]}" if len(parts) >= 3 else "en-US"
            return VoiceIdentity(
                provider_id=self.provider_id,
                voice_id=voice_id,
                name=voice_id,
                compatible_models=(EDGE_TTS_MODEL_ID,),
                languages=(lang, parts[0]),
                is_custom=False,
                preview_available=True,
                verified_metadata={"neural": True, "edge_tts": True},
                source="edge_tts_custom_id",
            )
        raise ProviderError(f"Edge TTS voice '{voice_id}' was not found.", "VOICE_NOT_FOUND")

    def validate_compatibility(
        self,
        model_id: str | None,
        voice_id: str,
        config: VoiceConfiguration | None,
        credentials: dict[str, Any],
    ) -> tuple[str, VoiceIdentity]:
        model = self.describe_model(model_id or EDGE_TTS_MODEL_ID, credentials)
        voice = self.get_voice(voice_id or DEFAULT_EDGE_VOICE, credentials)
        return model.model_id, voice

    def validate_connection(self, credentials: dict[str, Any], *, probe: bool = True) -> dict[str, Any]:
        base = self.capabilities()
        installed = _edge_tts_installed()
        models = self.list_models(credentials)
        voices = self.list_voices(credentials) if installed else []
        return base | {
            "status": "ready" if installed and voices else "unsupported",
            "reason": (
                f"Edge Neural TTS is ready with {len(voices)} curated voice(s) (no API key required)."
                if installed
                else "Install edge-tts to enable free neural voice synthesis."
            ),
            "models": [m.to_dict() for m in models],
            "voices_count": len(voices),
            "verification": {
                "credentials_present": True,
                "auth_verified": installed,
                "models_accessible": bool(models),
                "voice_discovery_ok": bool(voices),
                "narration_validated": installed,
            },
            "last_verified_at": datetime.now(UTC).isoformat(),
        }

    def generate_audition(
        self,
        voice_id: str,
        model_id: str | None,
        config: VoiceConfiguration | None,
        credentials: dict[str, Any],
        text: str,
        *,
        confirm_paid_preview: bool = False,
    ) -> SpeechAuditionResult:
        if not _edge_tts_installed():
            raise ProviderError("The edge-tts package is not installed.", "PROVIDER_UNAVAILABLE")
        sample_text = (text or "Think of one person in your office who still copies and pastes every day.").strip()[
            :MAX_AUDITION_TEXT_CHARS
        ]
        chosen_voice = voice_id if voice_id and (voice_id in _VOICE_IDS or voice_id.endswith("Neural")) else DEFAULT_EDGE_VOICE
        rate = _format_rate(config.speaking_rate if config else None)
        pitch = _format_pitch(config.pitch if config else None)
        with TemporaryDirectory(prefix="avs-edge-audition-") as tmp:
            mp3_path = Path(tmp) / "sample.mp3"
            wav_path = Path(tmp) / "sample.wav"
            try:
                _synthesize_mp3(sample_text, chosen_voice, mp3_path, rate=rate, pitch=pitch)
                _mp3_to_wav(mp3_path, wav_path, sample_rate=48000)
            except ProviderError:
                raise
            except Exception as exc:
                raise ProviderError(f"Edge TTS audition failed: {str(exc)[:240]}", "PROVIDER_UNAVAILABLE", True) from exc
            audio_bytes = wav_path.read_bytes()
            meta = wav_metadata(wav_path)
        return SpeechAuditionResult(
            audio_bytes=audio_bytes,
            mime="audio/wav",
            duration_seconds=meta["duration_seconds"],
            sample_rate=meta["sample_rate"],
            provider_id=self.provider_id,
            model_id=EDGE_TTS_MODEL_ID,
            voice_id=chosen_voice,
            origin=f"edge_tts:{EDGE_TTS_MODEL_ID}",
            is_paid=False,
            estimated_cost_usd=0.0,
            cost_basis="observed",
            cached=False,
            notice=f"Edge Neural TTS preview ({chosen_voice}).",
        )

    def synthesize(
        self,
        text: str,
        direction: str,
        destination: Path,
        *,
        model_id: str | None = None,
        voice_id: str | None = None,
        config: VoiceConfiguration | None = None,
        credentials: dict[str, Any] | None = None,
    ) -> SpeechSynthesisResult:
        if not _edge_tts_installed():
            raise ProviderError("The edge-tts package is not installed.", "PROVIDER_UNAVAILABLE")
        clean_text = (text or "").strip()
        if not clean_text:
            raise ProviderError("Narration text is empty.", "INVALID_PROVIDER_CONFIGURATION")
        chosen_voice = voice_id or (config.voice_id if config else None) or DEFAULT_EDGE_VOICE
        if not (chosen_voice in _VOICE_IDS or chosen_voice.endswith("Neural")):
            chosen_voice = DEFAULT_EDGE_VOICE
        rate = _format_rate(config.speaking_rate if config else None)
        pitch = _format_pitch(config.pitch if config else None)
        sample_rate = 24000 if (config and config.output_format == "wav_24k_mono") else 48000
        with TemporaryDirectory(prefix="avs-edge-tts-") as tmp:
            mp3_path = Path(tmp) / "speech.mp3"
            try:
                word_timings = _synthesize_mp3(clean_text, chosen_voice, mp3_path, rate=rate, pitch=pitch)
                _mp3_to_wav(mp3_path, destination, sample_rate=sample_rate)
            except ProviderError:
                raise
            except Exception as exc:
                raise ProviderError(f"Edge TTS synthesis failed: {str(exc)[:240]}", "PROVIDER_UNAVAILABLE", True) from exc
        meta = wav_metadata(destination)
        timing_source = "provider_word_boundary" if word_timings else "interpolated_fallback"
        if not word_timings:
            word_timings = interpolated_word_timings(clean_text, meta["duration_seconds"])
        return SpeechSynthesisResult(
            audio_path=destination,
            duration_seconds=meta["duration_seconds"],
            sample_rate=meta["sample_rate"],
            channels=meta["channels"],
            codec=meta["codec"],
            provider_id=self.provider_id,
            model_id=EDGE_TTS_MODEL_ID,
            voice_id=chosen_voice,
            origin=f"edge_tts:{EDGE_TTS_MODEL_ID}",
            license_note="Microsoft Edge Read Aloud neural voice via edge-tts; verify service terms before commercial distribution.",
            transcript=clean_text,
            word_timings=word_timings,
            timing_source=timing_source,
            usage={"characters": len(clean_text), "audio_seconds": meta["duration_seconds"]},
            cost_usd=0.0,
            cost_basis="observed",
        )
