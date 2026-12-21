"""Azure Speech, Cartesia, and Deepgram speech synthesis adapters."""

from __future__ import annotations

import os
import re
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import httpx

from studio import spending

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
from .speech_pricing import estimate_speech_cost, observed_speech_cost

_AZURE_REGION_RE = re.compile(r"^[a-z0-9-]{2,40}$")
CARTESIA_DEFAULT_VERSION = "2026-08-14"
CARTESIA_MODELS = (
    SpeechModelInfo(
        model_id="sonic-3.6",
        name="Cartesia Sonic 3.6",
        provider_id="cartesia",
        languages=("en", "es", "fr", "de", "hi", "ja", "pt", "zh", "ko", "it", "nl", "pl", "ru", "sv", "tr"),
        synthesis_modes=("file", "streaming_http"),
        supports_delivery_controls=("speaking_rate", "emotion"),
        supported_output_formats=("wav_24k_mono", "wav_48k_mono"),
    ),
    SpeechModelInfo(
        model_id="sonic-2",
        name="Cartesia Sonic 2",
        provider_id="cartesia",
        languages=("en", "es", "fr", "de", "hi", "ja", "pt", "zh"),
        synthesis_modes=("file", "streaming_http"),
        supports_delivery_controls=("speaking_rate",),
        supported_output_formats=("wav_24k_mono", "wav_48k_mono"),
    ),
)
DEEPGRAM_MODELS = (
    SpeechModelInfo(
        model_id="aura-2",
        name="Deepgram Aura-2",
        provider_id="deepgram",
        languages=("en", "es", "fr", "de", "it", "nl", "ja"),
        synthesis_modes=("file",),
        supports_delivery_controls=(),
        supported_output_formats=("wav_24k_mono", "wav_48k_mono"),
        max_input_chars=2000,
    ),
    SpeechModelInfo(
        model_id="aura",
        name="Deepgram Aura (v1)",
        provider_id="deepgram",
        languages=("en",),
        synthesis_modes=("file",),
        supports_delivery_controls=(),
        supported_output_formats=("wav_24k_mono", "wav_48k_mono"),
        max_input_chars=2000,
    ),
)


def is_speech_provider_enabled(provider_id: str) -> bool:
    disabled = {
        item.strip().lower()
        for item in os.getenv("STUDIO_DISABLED_SPEECH_PROVIDERS", "").split(",")
        if item.strip()
    }
    return provider_id.lower() not in disabled


def _map_http_status(provider_name: str, status: int) -> ProviderError:
    if status == 401:
        return ProviderError(f"{provider_name} rejected the configured API key (HTTP 401).", "AUTH_REQUIRED")
    if status == 402:
        return ProviderError(f"{provider_name} billing or quota limit reached (HTTP 402).", "PAYMENT_REQUIRED")
    if status == 403:
        return ProviderError(f"{provider_name} denied access (HTTP 403).", "API_PERMISSION_DENIED")
    if status == 404:
        return ProviderError(f"{provider_name} resource, voice, or model was not found (HTTP 404).", "VOICE_NOT_FOUND")
    if status == 429:
        return ProviderError(f"{provider_name} rate limit reached (HTTP 429).", "RATE_LIMITED", True)
    if status >= 500 or status == 408:
        return ProviderError(f"{provider_name} returned HTTP {status}.", "PROVIDER_UNAVAILABLE", True)
    return ProviderError(f"{provider_name} rejected the request (HTTP {status}).", "INVALID_PROVIDER_CONFIGURATION")


class AzureSpeechAdapter:
    """Azure AI Speech Services REST TTS adapter (regional endpoint + SSML)."""

    provider_id = "azure_speech"
    label = "Azure AI Speech"
    auth_type = "subscription_key_and_region"
    documentation_url = "https://learn.microsoft.com/en-us/azure/ai-services/speech-service/rest-text-to-speech"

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
                "multi_speaker": False,
                "pronunciation_dictionary": False,
                "pronunciation_inline": True,
                "ssml": True,
                "delivery_controls": ["style", "speaking_rate", "pitch", "pause_ms"],
                "voice_design": False,
                "custom_voices": False,
                "word_timing": False,
                "free_preview": False,
                "paid_preview": True,
                "output_formats": ["wav_24k_mono", "wav_48k_mono"],
            },
            "limits": {
                "default_model": "neural",
                "requires_region": True,
                "custom_voices_note": "Custom Neural Voice endpoints are not assumed available.",
            },
        }

    def _client(self, credentials: dict[str, Any]) -> httpx.Client:
        key = credentials.get("api_key")
        region = str(credentials.get("region") or "").strip().lower()
        if not isinstance(key, str) or not key.strip():
            raise ProviderError("Configure an Azure Speech subscription key in Connections.", "AUTH_REQUIRED")
        if not _AZURE_REGION_RE.fullmatch(region):
            raise ProviderError("Configure a valid Azure Speech region (e.g. eastus, centralindia).", "INVALID_PROVIDER_CONFIGURATION")
        return spending.http_client(
            base_url=f"https://{region}.tts.speech.microsoft.com",
            headers={
                "Ocp-Apim-Subscription-Key": key.strip(),
                "User-Agent": "AutonomousVideoStudio",
            },
            timeout=httpx.Timeout(60, connect=10),
            follow_redirects=False,
            trust_env=False,
        )

    def list_models(self, credentials: dict[str, Any]) -> list[SpeechModelInfo]:
        return [
            SpeechModelInfo(
                model_id="neural",
                name="Azure Neural TTS",
                provider_id=self.provider_id,
                languages=("en", "hi", "es", "fr", "de", "ja", "pt", "zh", "ta", "te", "bn", "mr"),
                synthesis_modes=("file",),
                supports_ssml=True,
                supports_delivery_controls=("style", "speaking_rate", "pitch", "pause_ms"),
                supported_output_formats=("wav_24k_mono", "wav_48k_mono"),
            )
        ]

    def describe_model(self, model_id: str, credentials: dict[str, Any]) -> SpeechModelInfo:
        if model_id != "neural":
            raise ProviderError(f"Unsupported Azure Speech model '{model_id}'.", "MODEL_UNAVAILABLE")
        return self.list_models(credentials)[0]

    def list_voices(
        self,
        credentials: dict[str, Any],
        *,
        model_id: str | None = None,
        language: str | None = None,
        query: str | None = None,
    ) -> list[VoiceIdentity]:
        with self._client(credentials) as http:
            try:
                resp = http.get("/cognitiveservices/voices/list")
            except httpx.TimeoutException as exc:
                raise ProviderError("Azure Speech voice discovery timed out.", "PROVIDER_TIMEOUT", True) from exc
            except httpx.RequestError as exc:
                raise ProviderError("Could not reach Azure Speech service.", "PROVIDER_UNAVAILABLE", True) from exc
        if not resp.is_success:
            raise _map_http_status("Azure Speech", resp.status_code)
        rows = resp.json()
        if not isinstance(rows, list):
            raise ProviderError("Azure Speech returned an unexpected voice list.", "PROVIDER_UNAVAILABLE")
        norm_lang = normalize_language_code(language).lower() if language else None
        q = query.strip().lower() if query else None
        voices: list[VoiceIdentity] = []
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("ShortName"), str):
                continue
            vid = row["ShortName"]
            locale = str(row.get("Locale") or "en-US")
            lang_short = locale.split("-")[0].lower()
            if norm_lang and norm_lang not in {locale.lower(), lang_short}:
                continue
            name = str(row.get("DisplayName") or vid)
            if q and q not in name.lower() and q not in vid.lower() and q not in locale.lower():
                continue
            meta = {}
            if row.get("Gender"):
                meta["gender"] = str(row["Gender"])
            if row.get("VoiceType"):
                meta["voice_type"] = str(row["VoiceType"])
            styles = tuple(str(s) for s in (row.get("StyleList") or []) if isinstance(s, str))
            voices.append(
                VoiceIdentity(
                    provider_id=self.provider_id,
                    voice_id=vid,
                    name=f"{name} ({locale})",
                    compatible_models=("neural",),
                    languages=(lang_short,),
                    locales=(locale,),
                    is_custom=False,
                    preview_available=True,
                    verified_metadata=meta,
                    styles=styles,
                    source="azure_voices_list",
                )
            )
        return voices

    def get_voice(self, voice_id: str, credentials: dict[str, Any]) -> VoiceIdentity:
        for voice in self.list_voices(credentials):
            if voice.voice_id == voice_id:
                return voice
        raise ProviderError(f"Azure Speech voice '{voice_id}' was not found.", "VOICE_NOT_FOUND")

    def validate_compatibility(
        self,
        model_id: str | None,
        voice_id: str,
        config: VoiceConfiguration | None,
        credentials: dict[str, Any],
    ) -> tuple[str, VoiceIdentity]:
        effective_model = model_id or "neural"
        self.describe_model(effective_model, credentials)
        voice = self.get_voice(voice_id, credentials)
        if config:
            if config.pronunciation_dictionary_id:
                raise ProviderError("Azure Speech uses inline SSML phonemes/aliases rather than external dictionaries.", "UNSUPPORTED_CAPABILITY")
            if config.style and voice.styles and config.style not in voice.styles:
                raise ProviderError(f"Voice '{voice.voice_id}' does not support style '{config.style}'.", "UNSUPPORTED_CAPABILITY")
        return effective_model, voice

    def validate_connection(self, credentials: dict[str, Any], *, probe: bool = True) -> dict[str, Any]:
        base = self.capabilities()
        has_creds = bool(credentials.get("api_key")) and bool(credentials.get("region"))
        layers = {
            "credentials_present": has_creds,
            "auth_verified": False,
            "models_accessible": False,
            "voice_discovery_ok": False,
            "narration_validated": False,
        }
        if not has_creds:
            return base | {
                "status": "not_connected",
                "reason": "Configure both an Azure Speech subscription key and region.",
                "verification": layers,
                "last_verified_at": None,
            }
        if not probe:
            return base | {
                "status": "untested",
                "reason": "Credentials stored. Run a connection test to verify Azure voice discovery.",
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
                "reason": f"Verified Azure Speech ({credentials.get('region')}) with {len(voices)} voices.",
                "models": [m.to_dict() for m in self.list_models(credentials)],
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
        estimate = estimate_speech_cost(self.provider_id, effective_model, text=sample_text, is_preview=True)
        if not confirm_paid_preview:
            raise ProviderError(
                f"Azure Speech auditions require paid synthesis (estimated ${estimate['estimated_usd'] or 0:.5f}). Confirm to generate.",
                "PAID_PREVIEW_CONFIRMATION_REQUIRED",
            )
        with TemporaryDirectory(prefix="avs-azure-audition-") as tmp:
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
                is_paid=True,
                estimated_cost_usd=res.cost_usd if res.cost_usd is not None else estimate["estimated_usd"],
                cost_basis=res.cost_basis if res.cost_usd is not None else estimate["basis"],
            )

    def _build_ssml(self, text: str, voice: VoiceIdentity, config: VoiceConfiguration | None) -> str:
        locale = voice.locales[0] if voice.locales else "en-US"
        body = xml_escape(text)
        if config and config.pause_ms:
            body = f"{body}<break time='{int(config.pause_ms)}ms'/>"
        if config and (config.speaking_rate is not None or config.pitch is not None):
            attrs = []
            if config.speaking_rate is not None:
                pct = round((config.speaking_rate - 1.0) * 100)
                attrs.append(f"rate='{pct:+d}%'")
            if config.pitch is not None:
                attrs.append(f"pitch='{config.pitch:+.1f}st'")
            body = f"<prosody {' '.join(attrs)}>{body}</prosody>"
        if config and config.style:
            body = f"<mstts:express-as style='{xml_escape(config.style)}'>{body}</mstts:express-as>"
        return (
            f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' "
            f"xmlns:mstts='https://www.w3.org/2001/mstts' xml:lang='{xml_escape(locale)}'>"
            f"<voice name='{xml_escape(voice.voice_id)}'>{body}</voice></speak>"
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
        requested_voice = voice_id or (config.voice_id if config else "")
        effective_model, voice = self.validate_compatibility(model_id or "neural", requested_voice, config, creds)
        ssml = self._build_ssml(text, voice, config)
        with self._client(creds) as http:
            try:
                resp = http.post(
                    "/cognitiveservices/v1",
                    content=ssml.encode("utf-8"),
                    headers={
                        "Content-Type": "application/ssml+xml",
                        "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm",
                    },
                )
            except httpx.TimeoutException as exc:
                raise ProviderError("Azure Speech synthesis timed out.", "PROVIDER_TIMEOUT", True) from exc
            except httpx.RequestError as exc:
                raise ProviderError("Could not reach Azure Speech service.", "PROVIDER_UNAVAILABLE", True) from exc
        if not resp.is_success:
            raise _map_http_status("Azure Speech", resp.status_code)
        if not resp.content.startswith(b"RIFF"):
            raise ProviderError("Azure Speech returned invalid WAV bytes.", "INVALID_AUDIO_RESPONSE")
        destination.write_bytes(resp.content)
        meta = wav_metadata(destination)
        usage = {"characters": len(text), "audio_seconds": meta["duration_seconds"]}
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
            origin=f"azure_speech:{effective_model}",
            license_note="Azure AI Speech generated audio; Microsoft service terms apply.",
            transcript=text,
            word_timings=interpolated_word_timings(text, meta["duration_seconds"]),
            timing_source="interpolated_fallback",
            usage=usage,
            cost_usd=cost_usd,
            cost_basis=cost_basis,
        )


class CartesiaAdapter:
    """Cartesia Sonic TTS REST adapter (/voices and /tts/bytes)."""

    provider_id = "cartesia"
    label = "Cartesia Sonic"
    auth_type = "api_key_and_version_header"
    documentation_url = "https://docs.cartesia.ai/api-reference/tts/bytes"

    def capabilities(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "stage": "speech",
            "label": self.label,
            "auth_type": self.auth_type,
            "documentation_url": self.documentation_url,
            "supports": {
                "file_generation": True,
                "streaming": True,
                "multi_speaker": False,
                "pronunciation_dictionary": False,
                "pronunciation_inline": True,
                "ssml": False,
                "delivery_controls": ["speaking_rate", "emotion"],
                "voice_design": False,
                "custom_voices": False,
                "word_timing": False,
                "free_preview": False,
                "paid_preview": True,
                "output_formats": ["wav_24k_mono", "wav_48k_mono"],
            },
            "limits": {
                "default_model": "sonic-3.6",
                "api_version": CARTESIA_DEFAULT_VERSION,
            },
        }

    def _client(self, credentials: dict[str, Any]) -> httpx.Client:
        key = credentials.get("api_key")
        if not isinstance(key, str) or not key.strip():
            raise ProviderError("Configure a Cartesia API key in Connections.", "AUTH_REQUIRED")
        version = str(credentials.get("api_version") or CARTESIA_DEFAULT_VERSION).strip()
        return spending.http_client(
            base_url="https://api.cartesia.ai",
            headers={
                "Authorization": f"Bearer {key.strip()}",
                "Cartesia-Version": version,
            },
            timeout=httpx.Timeout(60, connect=10),
            follow_redirects=False,
            trust_env=False,
        )

    def list_models(self, credentials: dict[str, Any]) -> list[SpeechModelInfo]:
        return list(CARTESIA_MODELS)

    def describe_model(self, model_id: str, credentials: dict[str, Any]) -> SpeechModelInfo:
        for model in CARTESIA_MODELS:
            if model.model_id == model_id:
                return model
        if model_id.startswith("sonic"):
            return SpeechModelInfo(
                model_id=model_id,
                name=f"Cartesia {model_id}",
                provider_id=self.provider_id,
                languages=CARTESIA_MODELS[0].languages,
                synthesis_modes=("file", "streaming_http"),
                supports_delivery_controls=("speaking_rate",),
                supported_output_formats=("wav_24k_mono", "wav_48k_mono"),
            )
        raise ProviderError(f"Unsupported Cartesia model '{model_id}'.", "MODEL_UNAVAILABLE")

    def list_voices(
        self,
        credentials: dict[str, Any],
        *,
        model_id: str | None = None,
        language: str | None = None,
        query: str | None = None,
    ) -> list[VoiceIdentity]:
        norm_lang = normalize_language_code(language).split("-")[0].lower() if language else None
        q = query.strip().lower() if query else None
        voices: list[VoiceIdentity] = []
        cursor: str | None = None
        with self._client(credentials) as http:
            for _ in range(6):
                params = {"limit": 100}
                if cursor:
                    params["starting_after"] = cursor
                try:
                    resp = http.get("/voices", params=params)
                except httpx.TimeoutException as exc:
                    raise ProviderError("Cartesia voice discovery timed out.", "PROVIDER_TIMEOUT", True) from exc
                except httpx.RequestError as exc:
                    raise ProviderError("Could not reach Cartesia.", "PROVIDER_UNAVAILABLE", True) from exc
                if not resp.is_success:
                    raise _map_http_status("Cartesia", resp.status_code)
                payload = resp.json()
                rows = payload.get("data") if isinstance(payload, dict) else payload
                if not isinstance(rows, list):
                    raise ProviderError("Cartesia returned an unexpected voice list.", "PROVIDER_UNAVAILABLE")
                for row in rows:
                    if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                        continue
                    vid = row["id"]
                    name = str(row.get("name") or vid)
                    v_lang = str(row.get("language") or "").lower()
                    if norm_lang and v_lang and norm_lang != v_lang:
                        continue
                    if q and q not in name.lower() and q not in vid.lower():
                        continue
                    meta = {}
                    if row.get("gender"):
                        meta["gender"] = str(row["gender"])
                    if row.get("description"):
                        meta["description"] = str(row["description"])[:120]
                    voices.append(
                        VoiceIdentity(
                            provider_id=self.provider_id,
                            voice_id=vid,
                            name=name,
                            compatible_models=tuple(m.model_id for m in CARTESIA_MODELS),
                            languages=(v_lang,) if v_lang else CARTESIA_MODELS[0].languages,
                            is_custom=bool(row.get("is_owner")),
                            preview_available=True,
                            verified_metadata=meta,
                            source="cartesia_voices",
                        )
                    )
                if not isinstance(payload, dict) or not payload.get("has_more") or not payload.get("next_page"):
                    break
                cursor = str(payload["next_page"])
        return voices

    def get_voice(self, voice_id: str, credentials: dict[str, Any]) -> VoiceIdentity:
        for voice in self.list_voices(credentials):
            if voice.voice_id == voice_id:
                return voice
        raise ProviderError(f"Cartesia voice '{voice_id}' was not found.", "VOICE_NOT_FOUND")

    def validate_compatibility(
        self,
        model_id: str | None,
        voice_id: str,
        config: VoiceConfiguration | None,
        credentials: dict[str, Any],
    ) -> tuple[str, VoiceIdentity]:
        effective_model = model_id or "sonic-3.6"
        self.describe_model(effective_model, credentials)
        voice = self.get_voice(voice_id, credentials)
        if config and config.pronunciation_dictionary_id:
            raise ProviderError("Cartesia does not support external pronunciation dictionaries.", "UNSUPPORTED_CAPABILITY")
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
                "reason": "Configure a Cartesia API key in Connections.",
                "verification": layers,
                "last_verified_at": None,
            }
        if not probe:
            return base | {
                "status": "untested",
                "reason": "Credentials stored. Run a connection test to verify Cartesia voice discovery.",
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
                "reason": f"Verified Cartesia with {len(voices)} accessible voices.",
                "models": [m.to_dict() for m in CARTESIA_MODELS],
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
        if not confirm_paid_preview:
            raise ProviderError(
                "Cartesia voice auditions require paid synthesis. Confirm to generate.",
                "PAID_PREVIEW_CONFIRMATION_REQUIRED",
            )
        with TemporaryDirectory(prefix="avs-cartesia-audition-") as tmp:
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
                is_paid=True,
                estimated_cost_usd=res.cost_usd,
                cost_basis=res.cost_basis,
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
        requested_voice = voice_id or (config.voice_id if config else "")
        effective_model, voice = self.validate_compatibility(
            model_id or (config.model_id if config else "sonic-3.6"),
            requested_voice,
            config,
            creds,
        )
        payload: dict[str, Any] = {
            "model_id": effective_model,
            "transcript": text,
            "voice": {"mode": "id", "id": voice.voice_id},
            "output_format": {"container": "wav", "encoding": "pcm_s16le", "sample_rate": 24000},
        }
        if config and config.language:
            payload["language"] = normalize_language_code(config.language).split("-")[0].lower()
        gen_cfg: dict[str, Any] = {}
        if config and config.speaking_rate is not None:
            gen_cfg["speed"] = max(0.6, min(1.5, config.speaking_rate))
        if config and config.emotion:
            gen_cfg["emotion"] = config.emotion
        if gen_cfg:
            payload["generation_config"] = gen_cfg

        with self._client(creds) as http:
            try:
                resp = http.post("/tts/bytes", json=payload)
            except httpx.TimeoutException as exc:
                raise ProviderError("Cartesia synthesis timed out.", "PROVIDER_TIMEOUT", True) from exc
            except httpx.RequestError as exc:
                raise ProviderError("Could not reach Cartesia.", "PROVIDER_UNAVAILABLE", True) from exc
        if not resp.is_success:
            raise _map_http_status("Cartesia", resp.status_code)
        if not resp.content.startswith(b"RIFF"):
            raise ProviderError("Cartesia returned invalid WAV bytes.", "INVALID_AUDIO_RESPONSE")
        destination.write_bytes(resp.content)
        meta = wav_metadata(destination)
        usage = {"characters": len(text), "audio_seconds": meta["duration_seconds"]}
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
            origin=f"cartesia:{effective_model}",
            license_note="Cartesia Sonic generated narration audio; Cartesia terms apply.",
            transcript=text,
            word_timings=interpolated_word_timings(text, meta["duration_seconds"]),
            timing_source="interpolated_fallback",
            usage=usage,
            cost_usd=cost_usd,
            cost_basis=cost_basis,
        )


class DeepgramAdapter:
    """Deepgram Aura / Aura-2 file-producing TTS adapter (/v1/models and /v1/speak)."""

    provider_id = "deepgram"
    label = "Deepgram Aura TTS"
    auth_type = "token_header"
    documentation_url = "https://developers.deepgram.com/docs/text-to-speech"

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
                "multi_speaker": False,
                "pronunciation_dictionary": False,
                "pronunciation_inline": True,
                "ssml": False,
                "delivery_controls": [],
                "voice_design": False,
                "custom_voices": False,
                "word_timing": False,
                "free_preview": False,
                "paid_preview": True,
                "output_formats": ["wav_24k_mono", "wav_48k_mono"],
            },
            "limits": {
                "default_model": "aura-2",
                "max_input_chars": 2000,
            },
        }

    def _client(self, credentials: dict[str, Any]) -> httpx.Client:
        key = credentials.get("api_key")
        if not isinstance(key, str) or not key.strip():
            raise ProviderError("Configure a Deepgram API key in Connections.", "AUTH_REQUIRED")
        return spending.http_client(
            base_url="https://api.deepgram.com/v1",
            headers={"Authorization": f"Token {key.strip()}"},
            timeout=httpx.Timeout(60, connect=10),
            follow_redirects=False,
            trust_env=False,
        )

    def list_models(self, credentials: dict[str, Any]) -> list[SpeechModelInfo]:
        return list(DEEPGRAM_MODELS)

    def describe_model(self, model_id: str, credentials: dict[str, Any]) -> SpeechModelInfo:
        for model in DEEPGRAM_MODELS:
            if model.model_id == model_id:
                return model
        raise ProviderError(f"Unsupported Deepgram TTS family '{model_id}'.", "MODEL_UNAVAILABLE")

    def list_voices(
        self,
        credentials: dict[str, Any],
        *,
        model_id: str | None = None,
        language: str | None = None,
        query: str | None = None,
    ) -> list[VoiceIdentity]:
        with self._client(credentials) as http:
            try:
                resp = http.get("/models")
            except httpx.TimeoutException as exc:
                raise ProviderError("Deepgram model discovery timed out.", "PROVIDER_TIMEOUT", True) from exc
            except httpx.RequestError as exc:
                raise ProviderError("Could not reach Deepgram.", "PROVIDER_UNAVAILABLE", True) from exc
        if not resp.is_success:
            raise _map_http_status("Deepgram", resp.status_code)
        payload = resp.json()
        tts_rows = payload.get("tts") if isinstance(payload, dict) else None
        if not isinstance(tts_rows, list):
            raise ProviderError("Deepgram returned an unexpected TTS models catalog.", "PROVIDER_UNAVAILABLE")
        norm_lang = normalize_language_code(language).split("-")[0].lower() if language else None
        q = query.strip().lower() if query else None
        voices: list[VoiceIdentity] = []
        for row in tts_rows:
            if not isinstance(row, dict):
                continue
            vid = str(row.get("canonical_name") or row.get("name") or "").strip()
            if not vid:
                continue
            family = "aura-2" if vid.startswith("aura-2") else "aura"
            if model_id and model_id != family:
                continue
            langs = tuple(
                str(code).split("-")[0].lower()
                for code in (row.get("languages") or [])
                if isinstance(code, str)
            ) or ("en",)
            if norm_lang and norm_lang not in langs:
                continue
            display = str(row.get("name") or vid)
            if q and q not in vid.lower() and q not in display.lower():
                continue
            raw_meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
            verified_meta = {
                str(k): str(raw_meta[k])
                for k in ("accent", "gender", "age")
                if isinstance(raw_meta.get(k), str) and raw_meta[k].strip()
            }
            voices.append(
                VoiceIdentity(
                    provider_id=self.provider_id,
                    voice_id=vid,
                    name=display,
                    compatible_models=(family,),
                    languages=langs,
                    is_custom=False,
                    preview_available=True,
                    verified_metadata=verified_meta,
                    source="deepgram_models",
                )
            )
        return voices

    def get_voice(self, voice_id: str, credentials: dict[str, Any]) -> VoiceIdentity:
        for voice in self.list_voices(credentials):
            if voice.voice_id == voice_id:
                return voice
        raise ProviderError(f"Deepgram voice '{voice_id}' was not found.", "VOICE_NOT_FOUND")

    def validate_compatibility(
        self,
        model_id: str | None,
        voice_id: str,
        config: VoiceConfiguration | None,
        credentials: dict[str, Any],
    ) -> tuple[str, VoiceIdentity]:
        voice = self.get_voice(voice_id, credentials)
        effective_model = model_id or voice.compatible_models[0]
        self.describe_model(effective_model, credentials)
        if effective_model not in voice.compatible_models:
            raise ProviderError(f"Voice '{voice_id}' belongs to {voice.compatible_models[0]}, not {effective_model}.", "MODEL_UNAVAILABLE")
        if config:
            lang = normalize_language_code(config.language).split("-")[0].lower()
            if lang not in voice.languages:
                raise ProviderError(f"Language '{config.language}' is unsupported by Deepgram voice '{voice_id}'.", "LANGUAGE_UNSUPPORTED")
            if config.pronunciation_dictionary_id:
                raise ProviderError("Deepgram Aura does not support external pronunciation dictionaries.", "UNSUPPORTED_CAPABILITY")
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
                "reason": "Configure a Deepgram API key in Connections.",
                "verification": layers,
                "last_verified_at": None,
            }
        if not probe:
            return base | {
                "status": "untested",
                "reason": "Credentials stored. Run a connection test to discover Aura voices.",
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
                "reason": f"Verified Deepgram Aura TTS with {len(voices)} voices.",
                "models": [m.to_dict() for m in DEEPGRAM_MODELS],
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
        estimate = estimate_speech_cost(self.provider_id, effective_model, text=sample_text, is_preview=True)
        if not confirm_paid_preview:
            raise ProviderError(
                f"Deepgram Aura auditions require paid synthesis (estimated ${estimate['estimated_usd'] or 0:.5f}). Confirm to generate.",
                "PAID_PREVIEW_CONFIRMATION_REQUIRED",
            )
        with TemporaryDirectory(prefix="avs-dg-audition-") as tmp:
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
                is_paid=True,
                estimated_cost_usd=res.cost_usd if res.cost_usd is not None else estimate["estimated_usd"],
                cost_basis=res.cost_basis if res.cost_usd is not None else estimate["basis"],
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
        requested_voice = voice_id or (config.voice_id if config else "aura-2-thalia-en")
        effective_model, voice = self.validate_compatibility(model_id, requested_voice, config, creds)
        with self._client(creds) as http:
            try:
                resp = http.post(
                    "/speak",
                    params={
                        "model": voice.voice_id,
                        "encoding": "linear16",
                        "container": "wav",
                        "sample_rate": 24000,
                    },
                    json={"text": text},
                )
            except httpx.TimeoutException as exc:
                raise ProviderError("Deepgram TTS synthesis timed out.", "PROVIDER_TIMEOUT", True) from exc
            except httpx.RequestError as exc:
                raise ProviderError("Could not reach Deepgram.", "PROVIDER_UNAVAILABLE", True) from exc
        if not resp.is_success:
            raise _map_http_status("Deepgram", resp.status_code)
        if not resp.content.startswith(b"RIFF"):
            raise ProviderError("Deepgram returned invalid WAV bytes.", "INVALID_AUDIO_RESPONSE")
        destination.write_bytes(resp.content)
        meta = wav_metadata(destination)
        dg_chars = resp.headers.get("dg-char-count")
        usage = {
            "characters": int(dg_chars) if dg_chars and dg_chars.isdigit() else len(text),
            "audio_seconds": meta["duration_seconds"],
        }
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
            origin=f"deepgram:{effective_model}",
            license_note="Deepgram Aura TTS generated audio; Deepgram terms apply.",
            transcript=text,
            word_timings=interpolated_word_timings(text, meta["duration_seconds"]),
            timing_source="interpolated_fallback",
            usage=usage,
            cost_usd=cost_usd,
            cost_basis=cost_basis,
            request_id=resp.headers.get("dg-request-id"),
        )
