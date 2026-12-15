"""Google Gemini TTS adapter supporting single-speaker and native multi-speaker synthesis."""

from __future__ import annotations

import base64
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from .http import ProviderError, client, path_segment, request
from .speech_base import (
    MAX_AUDITION_TEXT_CHARS,
    SpeechAuditionResult,
    SpeechModelInfo,
    SpeechSynthesisResult,
    VoiceConfiguration,
    VoiceIdentity,
    interpolated_word_timings,
    normalize_language_code,
    parse_pcm_mime_rate,
    wav_metadata,
    write_pcm_wav,
)
from .speech_pricing import estimate_speech_cost, observed_speech_cost

GEMINI_TTS_DEFAULT_MODEL = "gemini-2.5-flash-preview-tts"
GEMINI_TTS_LANGUAGES = (
    "ar", "bn", "de", "en", "es", "fr", "gu", "hi", "id", "it", "ja",
    "kn", "ko", "ml", "mr", "nl", "pa", "pl", "pt", "ro", "ru", "ta",
    "te", "th", "tr", "uk", "vi", "zh",
)
GEMINI_TTS_MODELS = (
    SpeechModelInfo(
        model_id="gemini-2.5-flash-preview-tts",
        name="Gemini 2.5 Flash Preview TTS",
        provider_id="gemini_tts",
        languages=GEMINI_TTS_LANGUAGES,
        synthesis_modes=("file",),
        supports_multi_speaker=True,
        supports_word_timing=False,
        supports_pronunciation_dict=False,
        supports_ssml=False,
        supports_delivery_controls=("style", "emotion", "delivery_instructions", "speaking_rate"),
        supported_output_formats=("pcm_24k", "wav_24k_mono", "wav_48k_mono"),
    ),
    SpeechModelInfo(
        model_id="gemini-2.5-pro-preview-tts",
        name="Gemini 2.5 Pro Preview TTS",
        provider_id="gemini_tts",
        languages=GEMINI_TTS_LANGUAGES,
        synthesis_modes=("file",),
        supports_multi_speaker=True,
        supports_word_timing=False,
        supports_pronunciation_dict=False,
        supports_ssml=False,
        supports_delivery_controls=("style", "emotion", "delivery_instructions", "speaking_rate"),
        supported_output_formats=("pcm_24k", "wav_24k_mono", "wav_48k_mono"),
    ),
)
# Official documented prebuilt Gemini TTS voice names (never inventing demographic traits).
GEMINI_PREBUILT_VOICES = (
    "Zephyr", "Puck", "Charon", "Kore", "Fenrir", "Leda", "Orus", "Aoede",
    "Callirrhoe", "Autonoe", "Enceladus", "Iapetus", "Umbriel", "Algieba",
    "Despina", "Erinome", "Algenib", "Rasalgethi", "Laomedeia", "Achernar",
    "Alnilam", "Schedar", "Gacrux", "Pulcherrima", "Achird", "Zubenelgenubi",
    "Vindemiatrix", "Sadachbia", "Sadaltager", "Sulafat",
)


def _is_tts_model(model_name: str) -> bool:
    return "tts" in model_name.lower()


def _extract_audio_part(response: dict[str, Any]) -> tuple[bytes, int]:
    candidates = response.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ProviderError("Gemini TTS returned no audio candidates.", "INVALID_AUDIO_RESPONSE")
    content = candidates[0].get("content") if isinstance(candidates[0], dict) else None
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list):
        raise ProviderError("Gemini TTS response lacked content parts.", "INVALID_AUDIO_RESPONSE")
    for part in parts:
        if not isinstance(part, dict):
            continue
        inline = part.get("inlineData") or part.get("inline_data")
        if isinstance(inline, dict) and isinstance(inline.get("data"), str):
            mime = inline.get("mimeType") or inline.get("mime_type") or "audio/L16;codec=pcm;rate=24000"
            rate = parse_pcm_mime_rate(str(mime), default_rate=24_000)
            try:
                pcm = base64.b64decode(inline["data"], validate=True)
            except ValueError as exc:
                raise ProviderError("Gemini TTS returned malformed base64 audio.", "INVALID_AUDIO_RESPONSE") from exc
            return pcm, rate
    raise ProviderError("Gemini TTS response contained no inline audio payload.", "INVALID_AUDIO_RESPONSE")


class GeminiTTSAdapter:
    """Google Gemini Speech Generation API adapter."""

    provider_id = "gemini_tts"
    label = "Google Gemini TTS"
    auth_type = "api_key_header"
    documentation_url = "https://ai.google.dev/gemini-api/docs/speech-generation"

    def capabilities(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "stage": "speech",
            "label": self.label,
            "auth_type": self.auth_type,
            "documentation_url": self.documentation_url,
            "supports": {
                "file_generation": True,
                "streaming": False,
                "multi_speaker": True,
                "max_native_speakers": 2,
                "pronunciation_dictionary": False,
                "pronunciation_inline": True,
                "ssml": False,
                "delivery_controls": ["style", "emotion", "delivery_instructions", "speaking_rate"],
                "voice_design": False,
                "custom_voices": False,
                "word_timing": False,
                "free_preview": False,
                "paid_preview": True,
                "output_formats": ["pcm_24k", "wav_24k_mono", "wav_48k_mono"],
                "languages": list(GEMINI_TTS_LANGUAGES),
            },
            "limits": {
                "default_model": GEMINI_TTS_DEFAULT_MODEL,
                "max_native_speakers": 2,
                "entitlement_note": "Validated separately from Gemini research models; requires TTS model access on the API key/project.",
            },
        }

    def list_models(self, credentials: dict[str, Any]) -> list[SpeechModelInfo]:
        if not credentials.get("api_key"):
            return list(GEMINI_TTS_MODELS)
        with client("gemini", credentials) as http:
            payload, _ = request(http, "GET", "models", params={"pageSize": 100})
        rows = payload.get("models") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise ProviderError("Gemini returned an unexpected model catalog.", "PROVIDER_UNAVAILABLE")
        known = {m.model_id: m for m in GEMINI_TTS_MODELS}
        discovered: list[SpeechModelInfo] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            raw_name = str(row.get("name") or "")
            mid = raw_name.removeprefix("models/")
            if not mid or not _is_tts_model(mid):
                continue
            if mid in known:
                discovered.append(known[mid])
            else:
                discovered.append(
                    SpeechModelInfo(
                        model_id=mid,
                        name=str(row.get("displayName") or mid),
                        provider_id=self.provider_id,
                        languages=GEMINI_TTS_LANGUAGES,
                        synthesis_modes=("file",),
                        supports_multi_speaker=True,
                        supports_delivery_controls=("style", "emotion", "delivery_instructions", "speaking_rate"),
                        supported_output_formats=("pcm_24k", "wav_24k_mono", "wav_48k_mono"),
                    )
                )
        return discovered

    def describe_model(self, model_id: str, credentials: dict[str, Any]) -> SpeechModelInfo:
        for model in GEMINI_TTS_MODELS:
            if model.model_id == model_id:
                return model
        if _is_tts_model(model_id):
            return SpeechModelInfo(
                model_id=model_id,
                name=model_id,
                provider_id=self.provider_id,
                languages=GEMINI_TTS_LANGUAGES,
                synthesis_modes=("file",),
                supports_multi_speaker=True,
                supports_delivery_controls=("style", "emotion", "delivery_instructions", "speaking_rate"),
                supported_output_formats=("pcm_24k", "wav_24k_mono", "wav_48k_mono"),
            )
        raise ProviderError(f"Model '{model_id}' is not a supported Gemini TTS model.", "MODEL_UNAVAILABLE")

    def list_voices(
        self,
        credentials: dict[str, Any],
        *,
        model_id: str | None = None,
        language: str | None = None,
        query: str | None = None,
    ) -> list[VoiceIdentity]:
        model_ids = tuple(m.model_id for m in GEMINI_TTS_MODELS)
        if model_id and not _is_tts_model(model_id):
            return []
        norm_lang = normalize_language_code(language).split("-")[0].lower() if language else None
        if norm_lang and norm_lang not in GEMINI_TTS_LANGUAGES:
            return []
        q = query.strip().lower() if query else None
        voices = []
        for name in GEMINI_PREBUILT_VOICES:
            if q and q not in name.lower():
                continue
            voices.append(
                VoiceIdentity(
                    provider_id=self.provider_id,
                    voice_id=name,
                    name=name,
                    compatible_models=model_ids,
                    languages=GEMINI_TTS_LANGUAGES,
                    is_custom=False,
                    preview_available=True,
                    verified_metadata={"prebuilt": True},
                    source="gemini_tts_documented",
                )
            )
        return voices

    def get_voice(self, voice_id: str, credentials: dict[str, Any]) -> VoiceIdentity:
        lookup = {v.lower(): v for v in GEMINI_PREBUILT_VOICES}
        canonical_name = lookup.get(voice_id.strip().lower())
        if not canonical_name:
            raise ProviderError(f"Voice '{voice_id}' is not a documented Gemini TTS voice.", "VOICE_NOT_FOUND")
        return VoiceIdentity(
            provider_id=self.provider_id,
            voice_id=canonical_name,
            name=canonical_name,
            compatible_models=tuple(m.model_id for m in GEMINI_TTS_MODELS),
            languages=GEMINI_TTS_LANGUAGES,
            is_custom=False,
            preview_available=True,
            verified_metadata={"prebuilt": True},
            source="gemini_tts_documented",
        )

    def validate_compatibility(
        self,
        model_id: str | None,
        voice_id: str,
        config: VoiceConfiguration | None,
        credentials: dict[str, Any],
    ) -> tuple[str, VoiceIdentity]:
        effective_model = model_id or GEMINI_TTS_DEFAULT_MODEL
        self.describe_model(effective_model, credentials)
        voice = self.get_voice(voice_id, credentials)
        if config:
            lang = normalize_language_code(config.language).split("-")[0].lower()
            if lang not in GEMINI_TTS_LANGUAGES:
                raise ProviderError(f"Language '{config.language}' is unsupported by Gemini TTS.", "LANGUAGE_UNSUPPORTED")
            if config.pronunciation_dictionary_id:
                raise ProviderError("Gemini TTS does not support external pronunciation dictionaries.", "UNSUPPORTED_CAPABILITY")
            if config.pitch is not None or config.stability is not None or config.similarity_boost is not None:
                raise ProviderError("Gemini TTS uses style/prompt direction instead of pitch or stability controls.", "UNSUPPORTED_CAPABILITY")
        return effective_model, voice

    def validate_connection(self, credentials: dict[str, Any], *, probe: bool = True) -> dict[str, Any]:
        base = self.capabilities()
        has_key = bool(credentials.get("api_key"))
        layers = {
            "credentials_present": has_key,
            "auth_verified": False,
            "models_accessible": False,
            "voice_discovery_ok": False,
            "narration_validated": False,
        }
        if not has_key:
            return base | {
                "status": "not_connected",
                "reason": "Configure a Google Gemini API key with TTS access in Connections.",
                "verification": layers,
                "last_verified_at": None,
            }
        if not probe:
            return base | {
                "status": "untested",
                "reason": "Credentials stored. Run a connection test to verify Gemini TTS model entitlement.",
                "verification": layers,
                "last_verified_at": None,
            }
        now_iso = datetime.now(UTC).isoformat()
        try:
            models = self.list_models(credentials)
            layers["auth_verified"] = True
            layers["models_accessible"] = bool(models)
            voices = self.list_voices(credentials)
            layers["voice_discovery_ok"] = bool(voices)
            if not models:
                return base | {
                    "status": "missing_permission",
                    "reason": "Gemini API authentication succeeded, but no Gemini TTS models were accessible for this key/project.",
                    "models": [],
                    "voices_count": len(voices),
                    "verification": layers,
                    "last_verified_at": now_iso,
                }
            return base | {
                "status": "ready",
                "reason": f"Verified Gemini TTS access: {len(models)} TTS model(s) and {len(voices)} documented voices.",
                "models": [m.to_dict() for m in models],
                "voices_count": len(voices),
                "verification": layers,
                "last_verified_at": now_iso,
            }
        except ProviderError as err:
            status = (
                "not_connected"
                if err.code == "AUTH_REQUIRED"
                else "missing_permission"
                if err.code == "API_PERMISSION_DENIED"
                else "degraded"
            )
            return base | {
                "status": status,
                "reason": str(err),
                "error_code": err.code,
                "verification": layers,
                "last_verified_at": now_iso,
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
        effective_model, voice = self.validate_compatibility(model_id, voice_id, config, credentials)
        sample_text = text.strip()[:MAX_AUDITION_TEXT_CHARS]
        estimate = estimate_speech_cost(self.provider_id, effective_model, text=sample_text, is_preview=True)
        if not confirm_paid_preview:
            raise ProviderError(
                f"Gemini TTS auditions require paid synthesis (estimated ${estimate['estimated_usd'] or 0:.5f}). Confirm to generate.",
                "PAID_PREVIEW_CONFIRMATION_REQUIRED",
            )
        with TemporaryDirectory(prefix="avs-gemini-audition-") as tmp:
            dest = Path(tmp) / "audition.wav"
            res = self.synthesize(
                sample_text,
                "Natural, clear narration preview",
                dest,
                model_id=effective_model,
                voice_id=voice.voice_id,
                config=config,
                credentials=credentials,
            )
            return SpeechAuditionResult(
                audio_bytes=dest.read_bytes(),
                mime="audio/wav",
                duration_seconds=res.duration_seconds,
                sample_rate=res.sample_rate,
                provider_id=self.provider_id,
                model_id=effective_model,
                voice_id=voice.voice_id,
                origin=res.origin,
                is_paid=True,
                estimated_cost_usd=res.cost_usd if res.cost_usd is not None else estimate["estimated_usd"],
                cost_basis=res.cost_basis if res.cost_usd is not None else estimate["basis"],
                nondeterministic=True,
                notice="Gemini TTS output is nondeterministic; final delivery may vary.",
            )

    def _build_prompt(self, text: str, direction: str, config: VoiceConfiguration | None) -> str:
        cues: list[str] = []
        if direction:
            cues.append(direction.strip())
        if config:
            if config.language:
                cues.append(f"Language: {config.language}")
            if config.style:
                cues.append(f"Style: {config.style}")
            if config.emotion:
                cues.append(f"Emotion: {config.emotion}")
            if config.delivery_instructions:
                cues.append(config.delivery_instructions)
            if config.speaking_rate:
                cues.append(f"Pace: {config.speaking_rate:.2f}x")
        if cues:
            return f"Read the transcript verbatim using these vocal directions ({'; '.join(cues)}):\n{text}"
        return f"Read the following transcript verbatim:\n{text}"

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
        creds = credentials or {}
        requested_voice = voice_id or (config.voice_id if config else "Kore")
        effective_model, voice = self.validate_compatibility(
            model_id or (config.model_id if config else None),
            requested_voice,
            config,
            creds,
        )
        prompt = self._build_prompt(text, direction, config)
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {
                            "voiceName": voice.voice_id,
                        }
                    }
                },
            },
        }
        safe_model = path_segment(effective_model, "Gemini TTS model")
        with client("gemini", creds) as http:
            response, request_id = request(
                http,
                "POST",
                f"models/{safe_model}:generateContent",
                json=payload,
                limit=24 * 1024 * 1024,
            )
        pcm, sample_rate = _extract_audio_part(response)
        write_pcm_wav(pcm, destination, sample_rate=sample_rate, channels=1, sampwidth=2)
        meta = wav_metadata(destination)
        raw_usage = response.get("usageMetadata") if isinstance(response.get("usageMetadata"), dict) else {}
        usage: dict[str, Any] = {
            "characters": len(text),
            "audio_seconds": meta["duration_seconds"],
        }
        if isinstance(raw_usage.get("promptTokenCount"), int):
            usage["input_tokens"] = raw_usage["promptTokenCount"]
        if isinstance(raw_usage.get("candidatesTokenCount"), int):
            usage["output_tokens"] = raw_usage["candidatesTokenCount"]
        if isinstance(raw_usage.get("totalTokenCount"), int):
            usage["total_tokens"] = raw_usage["totalTokenCount"]
        cost_usd, cost_basis, pricing_source = observed_speech_cost(self.provider_id, effective_model, usage=usage)
        if pricing_source:
            usage["pricing_source"] = pricing_source
        return SpeechSynthesisResult(
            audio_path=destination,
            duration_seconds=meta["duration_seconds"],
            sample_rate=meta["sample_rate"],
            channels=meta["channels"],
            codec=meta["codec"],
            provider_id=self.provider_id,
            model_id=effective_model,
            voice_id=voice.voice_id,
            origin=f"gemini_tts:{effective_model}",
            license_note="Google Gemini API generated narration audio; Google API terms apply.",
            transcript=text,
            word_timings=interpolated_word_timings(text, meta["duration_seconds"]),
            timing_source="interpolated_fallback",
            usage=usage,
            cost_usd=cost_usd,
            cost_basis=cost_basis,
            request_id=request_id,
        )

    def synthesize_multi_speaker(
        self,
        dialogue_lines: list[tuple[str, str]],
        speaker_voices: dict[str, str],
        direction: str,
        destination: Path,
        *,
        model_id: str | None = None,
        credentials: dict[str, Any] | None = None,
    ) -> SpeechSynthesisResult:
        """Synthesize a two-speaker dialogue using Gemini native multiSpeakerVoiceConfig."""
        if not 1 <= len(speaker_voices) <= 2:
            raise ProviderError(
                "Gemini native multi-speaker synthesis supports at most 2 distinct speakers per pass.",
                "UNSUPPORTED_CAPABILITY",
            )
        creds = credentials or {}
        effective_model = model_id or GEMINI_TTS_DEFAULT_MODEL
        self.describe_model(effective_model, creds)
        speaker_configs = []
        for speaker_name, raw_voice in speaker_voices.items():
            voice = self.get_voice(raw_voice, creds)
            speaker_configs.append({
                "speaker": speaker_name,
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice.voice_id}},
            })
        transcript_lines = [f"{speaker}: {line}" for speaker, line in dialogue_lines]
        full_transcript = "\n".join(transcript_lines)
        prompt = (
            f"Read the following multi-speaker script verbatim ({direction}):\n{full_transcript}"
            if direction
            else f"Read the following multi-speaker script verbatim:\n{full_transcript}"
        )
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "multiSpeakerVoiceConfig": {
                        "speakerVoiceConfigs": speaker_configs,
                    }
                },
            },
        }
        safe_model = path_segment(effective_model, "Gemini TTS model")
        with client("gemini", creds) as http:
            response, request_id = request(
                http,
                "POST",
                f"models/{safe_model}:generateContent",
                json=payload,
                limit=24 * 1024 * 1024,
            )
        pcm, sample_rate = _extract_audio_part(response)
        write_pcm_wav(pcm, destination, sample_rate=sample_rate, channels=1, sampwidth=2)
        meta = wav_metadata(destination)
        raw_usage = response.get("usageMetadata") if isinstance(response.get("usageMetadata"), dict) else {}
        usage: dict[str, Any] = {
            "characters": len(full_transcript),
            "audio_seconds": meta["duration_seconds"],
            "multi_speaker": True,
            "speakers": list(speaker_voices.keys()),
        }
        if isinstance(raw_usage.get("promptTokenCount"), int):
            usage["input_tokens"] = raw_usage["promptTokenCount"]
        if isinstance(raw_usage.get("candidatesTokenCount"), int):
            usage["output_tokens"] = raw_usage["candidatesTokenCount"]
        cost_usd, cost_basis, pricing_source = observed_speech_cost(self.provider_id, effective_model, usage=usage)
        if pricing_source:
            usage["pricing_source"] = pricing_source
        return SpeechSynthesisResult(
            audio_path=destination,
            duration_seconds=meta["duration_seconds"],
            sample_rate=meta["sample_rate"],
            channels=meta["channels"],
            codec=meta["codec"],
            provider_id=self.provider_id,
            model_id=effective_model,
            voice_id="+".join(speaker_voices.values()),
            origin=f"gemini_tts:{effective_model}",
            license_note="Google Gemini API multi-speaker narration audio; Google API terms apply.",
            transcript=" ".join(line for _, line in dialogue_lines),
            word_timings=interpolated_word_timings(" ".join(line for _, line in dialogue_lines), meta["duration_seconds"]),
            timing_source="interpolated_fallback",
            usage=usage,
            cost_usd=cost_usd,
            cost_basis=cost_basis,
            request_id=request_id,
        )
