"""Secure self-hosted (Kokoro-FastAPI) and local OS speech adapters."""

from __future__ import annotations

import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import httpx

from studio import spending

from ..media.audio import LANGUAGE_ALIASES, speak, speech_engine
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
    validate_allowlisted_endpoint,
    wav_metadata,
)

KOKORO_LANGUAGES = ("en", "en-gb", "es", "fr", "hi", "it", "ja", "pt", "zh")
KOKORO_MODEL = SpeechModelInfo(
    model_id="kokoro",
    name="Kokoro-82M (Apache-2.0)",
    provider_id="self_hosted_kokoro",
    languages=KOKORO_LANGUAGES,
    synthesis_modes=("file",),
    supports_multi_speaker=False,
    supports_word_timing=False,
    supports_pronunciation_dict=False,
    supports_ssml=False,
    supports_delivery_controls=("speaking_rate",),
    supported_output_formats=("wav_24k_mono", "wav_48k_mono"),
    max_input_chars=4000,
)


def self_hosted_allowlist() -> list[str]:
    raw = os.getenv("STUDIO_SELF_HOSTED_TTS_ALLOWLIST", "")
    return [item.strip() for item in raw.split(",") if item.strip()]


def _self_hosted_client(credentials: dict[str, Any]) -> tuple[httpx.Client, str]:
    endpoint = credentials.get("endpoint_url")
    if not isinstance(endpoint, str) or not endpoint.strip():
        raise ProviderError("Configure an allowlisted self-hosted TTS endpoint URL.", "AUTH_REQUIRED")
    origin = validate_allowlisted_endpoint(endpoint, self_hosted_allowlist())
    headers: dict[str, str] = {}
    token = credentials.get("auth_token") or credentials.get("api_key")
    if isinstance(token, str) and token.strip():
        if not token.isascii() or any(ord(c) < 32 or ord(c) == 127 for c in token):
            raise ProviderError("The self-hosted auth token is malformed.", "AUTH_REQUIRED")
        headers["Authorization"] = f"Bearer {token.strip()}"
    return (
        spending.http_client(
            base_url=origin,
            headers=headers,
            timeout=httpx.Timeout(60, connect=5),
            follow_redirects=False,
            trust_env=False,
        ),
        origin,
    )


class SelfHostedKokoroAdapter:
    """Isolated HTTP client for self-hosted Kokoro-FastAPI speech inference."""

    provider_id = "self_hosted_kokoro"
    label = "Self-hosted Kokoro TTS"
    auth_type = "allowlisted_endpoint_optional_bearer"
    documentation_url = "https://github.com/remsky/Kokoro-FastAPI"

    def capabilities(self) -> dict[str, Any]:
        allowlist = self_hosted_allowlist()
        return {
            "provider_id": self.provider_id,
            "stage": "speech",
            "label": self.label,
            "auth_type": self.auth_type,
            "documentation_url": self.documentation_url,
            "supports": {
                "file_generation": True,
                "streaming": False,
                "multi_speaker": False,
                "pronunciation_dictionary": False,
                "pronunciation_inline": True,
                "ssml": False,
                "delivery_controls": ["speaking_rate"],
                "voice_design": False,
                "custom_voices": False,
                "word_timing": False,
                "free_preview": True,
                "paid_preview": False,
                "output_formats": ["wav_24k_mono", "wav_48k_mono"],
                "languages": list(KOKORO_LANGUAGES),
            },
            "limits": {
                "default_model": "kokoro",
                "license": "Apache-2.0 (Kokoro-82M)",
                "allowlist_configured": bool(allowlist),
                "allowlisted_origins": allowlist,
                "hardware_requirements": "CPU (~2-4 vCPU, 2 GB RAM) or CUDA GPU (1+ GB VRAM) in an isolated inference service.",
                "cost_disclaimer": "No external API fee, but infrastructure, GPU/CPU compute, electricity, and maintenance costs apply.",
            },
        }

    def list_models(self, credentials: dict[str, Any]) -> list[SpeechModelInfo]:
        return [KOKORO_MODEL]

    def describe_model(self, model_id: str, credentials: dict[str, Any]) -> SpeechModelInfo:
        if model_id in {"kokoro", "kokoro-82m"}:
            return KOKORO_MODEL
        raise ProviderError(f"Model '{model_id}' is unsupported on Self-hosted Kokoro.", "MODEL_UNAVAILABLE")

    def list_voices(
        self,
        credentials: dict[str, Any],
        *,
        model_id: str | None = None,
        language: str | None = None,
        query: str | None = None,
    ) -> list[VoiceIdentity]:
        if model_id and model_id not in {"kokoro", "kokoro-82m"}:
            return []
        http, _ = _self_hosted_client(credentials)
        with http:
            try:
                resp = http.get("/v1/audio/voices")
            except httpx.TimeoutException as exc:
                raise ProviderError("Self-hosted TTS server timed out.", "PROVIDER_TIMEOUT", True) from exc
            except httpx.RequestError as exc:
                raise ProviderError("Could not reach the self-hosted TTS service.", "PROVIDER_UNAVAILABLE", True) from exc
        if resp.status_code in {401, 403}:
            raise ProviderError("Self-hosted TTS server rejected authentication.", "AUTH_REQUIRED")
        if not resp.is_success:
            raise ProviderError(f"Self-hosted TTS server returned HTTP {resp.status_code}.", "PROVIDER_UNAVAILABLE", True)
        try:
            payload = resp.json()
        except ValueError as exc:
            raise ProviderError("Self-hosted TTS server returned invalid JSON.", "PROVIDER_UNAVAILABLE") from exc
        raw_voices = payload.get("voices") if isinstance(payload, dict) else payload
        if not isinstance(raw_voices, list):
            raise ProviderError("Self-hosted TTS server returned an unexpected voice list.", "PROVIDER_UNAVAILABLE")

        norm_lang = normalize_language_code(language).split("-")[0].lower() if language else None
        q = query.strip().lower() if query else None
        voices: list[VoiceIdentity] = []
        for entry in raw_voices:
            vid = entry if isinstance(entry, str) else (entry.get("id") or entry.get("voice_id") if isinstance(entry, dict) else None)
            if not isinstance(vid, str) or not vid.strip():
                continue
            vid = vid.strip()
            # Kokoro voice prefixes follow <lang><gender>_<name> (e.g. af_bella, bf_emma, jf_alpha).
            prefix_lang = {
                "a": "en",
                "b": "en",
                "e": "es",
                "f": "fr",
                "h": "hi",
                "i": "it",
                "j": "ja",
                "p": "pt",
                "z": "zh",
            }.get(vid[0].lower()) if len(vid) >= 3 and vid[2] == "_" else None
            if norm_lang and prefix_lang and norm_lang != prefix_lang:
                continue
            if q and q not in vid.lower():
                continue
            voices.append(
                VoiceIdentity(
                    provider_id=self.provider_id,
                    voice_id=vid,
                    name=vid,
                    compatible_models=("kokoro",),
                    languages=(prefix_lang,) if prefix_lang else KOKORO_LANGUAGES,
                    is_custom=False,
                    preview_available=True,
                    verified_metadata={"license": "Apache-2.0", "runtime": "self_hosted"},
                    source="self_hosted_kokoro_endpoint",
                )
            )
        return voices

    def get_voice(self, voice_id: str, credentials: dict[str, Any]) -> VoiceIdentity:
        for voice in self.list_voices(credentials):
            if voice.voice_id == voice_id:
                return voice
        raise ProviderError(f"Voice '{voice_id}' was not found on the self-hosted Kokoro server.", "VOICE_NOT_FOUND")

    def validate_compatibility(
        self,
        model_id: str | None,
        voice_id: str,
        config: VoiceConfiguration | None,
        credentials: dict[str, Any],
    ) -> tuple[str, VoiceIdentity]:
        effective_model = model_id or "kokoro"
        self.describe_model(effective_model, credentials)
        voice = self.get_voice(voice_id, credentials)
        if config:
            lang = normalize_language_code(config.language).split("-")[0].lower()
            if lang not in KOKORO_LANGUAGES:
                raise ProviderError(f"Language '{config.language}' is unsupported by Kokoro.", "LANGUAGE_UNSUPPORTED")
            if config.pronunciation_dictionary_id:
                raise ProviderError("Kokoro does not support external pronunciation dictionaries.", "UNSUPPORTED_CAPABILITY")
            if config.pitch is not None or config.stability is not None or config.similarity_boost is not None:
                raise ProviderError("Self-hosted Kokoro supports speaking_rate only.", "UNSUPPORTED_CAPABILITY")
        return effective_model, voice

    def validate_connection(self, credentials: dict[str, Any], *, probe: bool = True) -> dict[str, Any]:
        base = self.capabilities()
        endpoint = credentials.get("endpoint_url")
        layers = {
            "credentials_present": bool(endpoint),
            "auth_verified": False,
            "models_accessible": False,
            "voice_discovery_ok": False,
            "narration_validated": False,
        }
        if not endpoint:
            return base | {
                "status": "not_connected",
                "reason": "Configure an allowlisted self-hosted TTS endpoint URL in Connections.",
                "verification": layers,
                "last_verified_at": None,
            }
        try:
            validate_allowlisted_endpoint(str(endpoint), self_hosted_allowlist())
        except ProviderError as err:
            return base | {
                "status": "missing_permission",
                "reason": str(err),
                "error_code": err.code,
                "verification": layers,
                "last_verified_at": None,
            }
        if not probe:
            return base | {
                "status": "untested",
                "reason": "Endpoint allowlisted. Run a connection test to verify server readiness and voices.",
                "verification": layers,
                "last_verified_at": None,
            }
        now_iso = datetime.now(UTC).isoformat()
        try:
            voices = self.list_voices(credentials)
            layers["auth_verified"] = True
            layers["models_accessible"] = True
            layers["voice_discovery_ok"] = bool(voices)
            return base | {
                "status": "ready" if voices else "missing_permission",
                "reason": (
                    f"Self-hosted Kokoro service reachable with {len(voices)} voices. Host compute costs apply."
                    if voices
                    else "Self-hosted endpoint responded, but no voices were listed."
                ),
                "models": [KOKORO_MODEL.to_dict()],
                "voices_count": len(voices),
                "verification": layers,
                "last_verified_at": now_iso,
            }
        except ProviderError as err:
            return base | {
                "status": "not_connected" if err.code == "AUTH_REQUIRED" else "degraded",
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
        with TemporaryDirectory(prefix="avs-kokoro-audition-") as tmp:
            dest = Path(tmp) / "audition.wav"
            res = self.synthesize(
                sample_text,
                "",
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
                is_paid=False,
                estimated_cost_usd=None,
                cost_basis="unavailable",
                notice="Self-hosted inference sample; no cloud API fee, host compute costs apply.",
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
        creds = credentials or {}
        requested_voice = voice_id or (config.voice_id if config else "af_heart")
        effective_model, voice = self.validate_compatibility(
            model_id or (config.model_id if config else None),
            requested_voice,
            config,
            creds,
        )
        payload: dict[str, Any] = {
            "model": effective_model,
            "input": text,
            "voice": voice.voice_id,
            "response_format": "wav",
        }
        if config and config.speaking_rate is not None:
            payload["speed"] = max(0.5, min(2.0, config.speaking_rate))

        http, _ = _self_hosted_client(creds)
        with http:
            try:
                resp = http.post("/v1/audio/speech", json=payload)
            except httpx.TimeoutException as exc:
                raise ProviderError("Self-hosted TTS synthesis timed out.", "PROVIDER_TIMEOUT", True) from exc
            except httpx.RequestError as exc:
                raise ProviderError("Could not reach the self-hosted TTS server.", "PROVIDER_UNAVAILABLE", True) from exc
        if resp.status_code in {401, 403}:
            raise ProviderError("Self-hosted TTS server rejected credentials.", "AUTH_REQUIRED")
        if resp.status_code == 404:
            raise ProviderError("Requested voice or model not found on self-hosted TTS server.", "VOICE_NOT_FOUND")
        if not resp.is_success:
            raise ProviderError(f"Self-hosted TTS server failed (HTTP {resp.status_code}).", "PROVIDER_UNAVAILABLE", True)
        if not resp.content.startswith(b"RIFF"):
            raise ProviderError("Self-hosted TTS server did not return a valid WAV file.", "INVALID_AUDIO_RESPONSE")
        destination.write_bytes(resp.content)
        meta = wav_metadata(destination)
        usage = {
            "characters": len(text),
            "audio_seconds": meta["duration_seconds"],
            "self_hosted": True,
            "cost_note": "No cloud API charge; self-hosted compute/GPU/electricity costs apply.",
        }
        return SpeechSynthesisResult(
            audio_path=destination,
            duration_seconds=meta["duration_seconds"],
            sample_rate=meta["sample_rate"],
            channels=meta["channels"],
            codec=meta["codec"],
            provider_id=self.provider_id,
            model_id=effective_model,
            voice_id=voice.voice_id,
            origin=f"self_hosted_kokoro:{effective_model}",
            license_note="Self-hosted Kokoro-82M (Apache-2.0); local infrastructure costs apply.",
            transcript=text,
            word_timings=interpolated_word_timings(text, meta["duration_seconds"]),
            timing_source="interpolated_fallback",
            usage=usage,
            cost_usd=None,
            cost_basis="unavailable",
        )


class LocalSystemSpeechAdapter:
    """Adapter wrapping the existing Windows SAPI / eSpeak NG offline fallback engine."""

    provider_id = "local_system"
    label = "Local System Speech (Offline Fallback)"
    auth_type = "none"
    documentation_url = "https://learn.microsoft.com/en-us/dotnet/api/system.speech.synthesis.speechsynthesizer"

    def capabilities(self) -> dict[str, Any]:
        engine = speech_engine()
        return {
            "provider_id": self.provider_id,
            "stage": "speech",
            "label": self.label,
            "auth_type": self.auth_type,
            "documentation_url": self.documentation_url,
            "supports": {
                "file_generation": bool(engine),
                "streaming": False,
                "multi_speaker": False,
                "pronunciation_dictionary": False,
                "pronunciation_inline": True,
                "ssml": False,
                "delivery_controls": [],
                "voice_design": False,
                "custom_voices": False,
                "word_timing": False,
                "free_preview": True,
                "paid_preview": False,
                "output_formats": ["wav_22k_mono", "wav_48k_mono"],
                "languages": ["en"],
            },
            "limits": {
                "default_model": engine or "unavailable",
                "engine": engine,
                "distribution_note": "Fallback local system voices require distribution-rights verification before publishing.",
            },
        }

    def list_models(self, credentials: dict[str, Any]) -> list[SpeechModelInfo]:
        engine = speech_engine()
        if not engine:
            return []
        return [
            SpeechModelInfo(
                model_id=engine,
                name=f"Local {engine}",
                provider_id=self.provider_id,
                languages=("en",),
                synthesis_modes=("file",),
                supported_output_formats=("wav_22k_mono", "wav_48k_mono"),
            )
        ]

    def describe_model(self, model_id: str, credentials: dict[str, Any]) -> SpeechModelInfo:
        models = self.list_models(credentials)
        if not models:
            raise ProviderError("No local system speech engine is installed.", "MODEL_UNAVAILABLE")
        return models[0]

    def list_voices(
        self,
        credentials: dict[str, Any],
        *,
        model_id: str | None = None,
        language: str | None = None,
        query: str | None = None,
    ) -> list[VoiceIdentity]:
        from ..media.voice_audition import available_voice_auditions

        engine = speech_engine()
        if not engine:
            return []
        available = set(available_voice_auditions()) or {"system"}
        norm_lang = normalize_language_code(language).split("-")[0].lower() if language else None
        if norm_lang and norm_lang != "en":
            return []
        q = query.strip().lower() if query else None
        voices = []
        for vid in ("system", "system-female", "system-male"):
            if vid not in available:
                continue
            if q and q not in vid:
                continue
            voices.append(
                VoiceIdentity(
                    provider_id=self.provider_id,
                    voice_id=vid,
                    name=vid.replace("-", " ").title(),
                    compatible_models=(engine,),
                    languages=("en",),
                    is_custom=False,
                    preview_available=vid in available,
                    verified_metadata={"engine": engine, "local": True},
                    source="local_os_engine",
                )
            )
        return voices

    def get_voice(self, voice_id: str, credentials: dict[str, Any]) -> VoiceIdentity:
        for voice in self.list_voices(credentials):
            if voice.voice_id == voice_id:
                return voice
        raise ProviderError(f"Local system voice '{voice_id}' is unavailable.", "VOICE_NOT_FOUND")

    def validate_compatibility(
        self,
        model_id: str | None,
        voice_id: str,
        config: VoiceConfiguration | None,
        credentials: dict[str, Any],
    ) -> tuple[str, VoiceIdentity]:
        model = self.describe_model(model_id or "system", credentials)
        voice = self.get_voice(voice_id, credentials)
        return model.model_id, voice

    def validate_connection(self, credentials: dict[str, Any], *, probe: bool = True) -> dict[str, Any]:
        base = self.capabilities()
        engine = speech_engine()
        models = self.list_models(credentials)
        voices = self.list_voices(credentials) if engine else []
        return base | {
            "status": "ready" if engine and voices else "unsupported",
            "reason": (
                f"Local speech engine '{engine}' is active with {len(voices)} English voice(s)."
                if engine
                else "No local speech engine (eSpeak NG or Windows SAPI) was found."
            ),
            "models": [m.to_dict() for m in models],
            "voices_count": len(voices),
            "verification": {
                "credentials_present": True,
                "auth_verified": bool(engine),
                "models_accessible": bool(models),
                "voice_discovery_ok": bool(voices),
                "narration_validated": bool(voices),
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
        from ..media.voice_audition import SAMPLE as LOCAL_AUDITION_SAMPLE
        from ..media.voice_audition import voice_audition

        engine = speech_engine()
        if not engine:
            raise ProviderError("The local speech engine is unavailable.", "PROVIDER_UNAVAILABLE")
        lang = normalize_language_code(config.language if config else "en")
        audio_bytes = voice_audition(voice_id, lang)
        with TemporaryDirectory(prefix="avs-local-meta-") as tmp:
            p = Path(tmp) / "s.wav"
            p.write_bytes(audio_bytes)
            meta = wav_metadata(p)
        return SpeechAuditionResult(
            audio_bytes=audio_bytes,
            mime="audio/wav",
            duration_seconds=meta["duration_seconds"],
            sample_rate=meta["sample_rate"],
            provider_id=self.provider_id,
            model_id=engine,
            voice_id=voice_id,
            origin=f"fallback_system_tts:{engine}",
            is_paid=False,
            estimated_cost_usd=0.0,
            cost_basis="observed",
            cached=True,
            notice=f"Local {engine} fixed audition sample: '{LOCAL_AUDITION_SAMPLE}'",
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
        engine = speech_engine()
        if not engine:
            raise ProviderError("No local system speech engine is installed.", "PROVIDER_UNAVAILABLE")
        requested_voice = voice_id or (config.voice_id if config else "system")
        if requested_voice not in {"system", "system-female", "system-male"}:
            requested_voice = "system"
        raw_lang = (config.language if config else "en").lower()
        language = LANGUAGE_ALIASES.get(raw_lang, raw_lang)
        try:
            effective_name = speak(text, destination.parent, destination, language, requested_voice, engine)
        except (ValueError, subprocess.TimeoutExpired, OSError) as exc:
            raise ProviderError(str(exc), "PROVIDER_UNAVAILABLE") from exc
        meta = wav_metadata(destination)
        return SpeechSynthesisResult(
            audio_path=destination,
            duration_seconds=meta["duration_seconds"],
            sample_rate=meta["sample_rate"],
            channels=meta["channels"],
            codec=meta["codec"],
            provider_id=self.provider_id,
            model_id=engine,
            voice_id=effective_name,
            origin=f"fallback_system_tts:{engine}",
            license_note="Fallback local system speech; confirm distribution rights.",
            transcript=text,
            word_timings=interpolated_word_timings(text, meta["duration_seconds"]),
            timing_source="interpolated_fallback",
            usage={"characters": len(text), "audio_seconds": meta["duration_seconds"]},
            cost_usd=0.0,
            cost_basis="observed",
        )
