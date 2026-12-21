"""ElevenLabs TTS, voice discovery, alignment, and authorized custom voice adapter."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import httpx

from studio import spending

from .http import ProviderError, path_segment
from .speech_base import (
    MAX_AUDITION_TEXT_CHARS,
    SpeechAuditionResult,
    SpeechModelInfo,
    SpeechSynthesisResult,
    VoiceConfiguration,
    VoiceIdentity,
    character_alignment_to_words,
    interpolated_word_timings,
    normalize_language_code,
    ssrf_safe_preview_download,
    wav_metadata,
    write_pcm_wav,
)
from .speech_pricing import estimate_speech_cost, observed_speech_cost

ELEVENLABS_BASE = "https://api.elevenlabs.io/v1"


def _elevenlabs_client(credentials: dict[str, Any]) -> httpx.Client:
    key = credentials.get("api_key")
    if not isinstance(key, str) or not key.strip():
        raise ProviderError("Configure an ElevenLabs API key in Connections.", "AUTH_REQUIRED")
    if not key.isascii() or any(ord(ch) < 32 or ord(ch) == 127 for ch in key):
        raise ProviderError("The configured ElevenLabs API key is malformed.", "AUTH_REQUIRED")
    return spending.http_client(
        base_url=ELEVENLABS_BASE,
        headers={"xi-api-key": key.strip()},
        timeout=httpx.Timeout(90, connect=10),
        follow_redirects=False,
        trust_env=False,
    )


def _map_elevenlabs_error(status: int, content: bytes) -> ProviderError:
    detail_status = None
    detail_message = None
    try:
        parsed = json.loads(content)
        detail = parsed.get("detail") if isinstance(parsed, dict) else None
        if isinstance(detail, dict):
            detail_status = str(detail.get("status") or "").lower()
            detail_message = detail.get("message")
        elif isinstance(detail, str):
            detail_message = detail
    except (ValueError, UnicodeError):
        pass

    if status == 401:
        return ProviderError("ElevenLabs rejected the configured API key (HTTP 401).", "AUTH_REQUIRED")
    if status == 402 or detail_status in {"quota_exceeded", "insufficient_credits", "character_limit_exceeded"}:
        return ProviderError(
            "ElevenLabs quota or character credit balance is exhausted.",
            "QUOTA_EXCEEDED",
        )
    if status == 403:
        return ProviderError(
            "ElevenLabs denied this operation (HTTP 403). Verify plan tier and API key permissions.",
            "API_PERMISSION_DENIED",
        )
    if status == 404:
        return ProviderError(
            "The requested ElevenLabs voice or model was not found on this account (HTTP 404).",
            "VOICE_NOT_FOUND",
        )
    if status == 429:
        return ProviderError("ElevenLabs rate limit reached (HTTP 429).", "RATE_LIMITED", True)
    if status >= 500 or status == 408:
        return ProviderError(f"ElevenLabs service returned HTTP {status}.", "PROVIDER_UNAVAILABLE", True)
    msg = detail_message if isinstance(detail_message, str) and len(detail_message) < 200 else f"HTTP {status}"
    return ProviderError(f"ElevenLabs rejected the request ({msg}).", "INVALID_PROVIDER_CONFIGURATION")


def _request_json(http: httpx.Client, method: str, path: str, **kwargs) -> tuple[Any, httpx.Headers]:
    try:
        response = http.request(method, path, **kwargs)
    except httpx.TimeoutException as exc:
        raise ProviderError("ElevenLabs request timed out.", "PROVIDER_TIMEOUT", True) from exc
    except httpx.RequestError as exc:
        raise ProviderError("Could not reach ElevenLabs.", "PROVIDER_UNAVAILABLE", True) from exc
    if not response.is_success:
        raise _map_elevenlabs_error(response.status_code, response.content[:16384])
    try:
        return response.json(), response.headers
    except ValueError as exc:
        raise ProviderError("ElevenLabs returned malformed JSON.", "PROVIDER_UNAVAILABLE") from exc


def _decode_audio_bytes_to_wav(audio_bytes: bytes, source_ext: str, destination: Path) -> None:
    if source_ext == "pcm_24000":
        write_pcm_wav(audio_bytes, destination, sample_rate=24_000, channels=1, sampwidth=2)
        return
    with TemporaryDirectory(prefix="avs-el-decode-") as tmp:
        src = Path(tmp) / f"source.{source_ext}"
        src.write_bytes(audio_bytes)
        from ..media.audio import run_local

        res = run_local(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-i",
                str(src),
                "-ar",
                "48000",
                "-ac",
                "1",
                str(destination),
            ],
            timeout=30,
        )
        if res.returncode or not destination.is_file():
            raise ProviderError("Failed to decode ElevenLabs audio stream.", "INVALID_AUDIO_RESPONSE")


class ElevenLabsAdapter:
    """Production ElevenLabs TTS adapter using documented v1 REST endpoints."""

    provider_id = "elevenlabs"
    label = "ElevenLabs"
    auth_type = "api_key_header"
    documentation_url = "https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps"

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
                "multi_speaker": True,
                "pronunciation_dictionary": True,
                "pronunciation_inline": True,
                "ssml": False,
                "delivery_controls": ["stability", "similarity_boost", "expressiveness", "speaking_rate"],
                "voice_design": True,
                "custom_voices": True,
                "word_timing": True,
                "free_preview": True,
                "paid_preview": True,
                "output_formats": ["pcm_24k", "wav_48k_mono", "mp3"],
            },
            "limits": {
                "default_model": "eleven_multilingual_v2",
                "max_audition_chars": MAX_AUDITION_TEXT_CHARS,
            },
        }

    def list_models(self, credentials: dict[str, Any]) -> list[SpeechModelInfo]:
        with _elevenlabs_client(credentials) as http:
            payload, _ = _request_json(http, "GET", "/models")
        if not isinstance(payload, list):
            raise ProviderError("ElevenLabs returned an unexpected model catalog.", "PROVIDER_UNAVAILABLE")
        models: list[SpeechModelInfo] = []
        for row in payload:
            if not isinstance(row, dict) or not row.get("can_do_text_to_speech"):
                continue
            mid = row.get("model_id")
            if not isinstance(mid, str) or not mid:
                continue
            langs = tuple(
                str(lang.get("language_id"))
                for lang in (row.get("languages") or [])
                if isinstance(lang, dict) and lang.get("language_id")
            )
            controls = ["stability", "similarity_boost"]
            if row.get("can_use_style"):
                controls.append("expressiveness")
            controls.append("speaking_rate")
            models.append(
                SpeechModelInfo(
                    model_id=mid,
                    name=str(row.get("name") or mid),
                    provider_id=self.provider_id,
                    languages=langs,
                    synthesis_modes=("file", "streaming_http"),
                    supports_multi_speaker="v3" in mid.lower() or "dialogue" in mid.lower(),
                    supports_word_timing=True,
                    supports_pronunciation_dict=True,
                    supports_ssml=False,
                    supports_delivery_controls=tuple(controls),
                    supported_output_formats=("pcm_24k", "mp3", "wav_48k_mono"),
                    max_input_chars=row.get("max_characters_request_subscribed_user") or row.get("max_characters_request_free_user"),
                )
            )
        return models

    def describe_model(self, model_id: str, credentials: dict[str, Any]) -> SpeechModelInfo:
        for model in self.list_models(credentials):
            if model.model_id == model_id:
                return model
        raise ProviderError(f"Model '{model_id}' is not accessible on this ElevenLabs account.", "MODEL_UNAVAILABLE")

    def list_voices(
        self,
        credentials: dict[str, Any],
        *,
        model_id: str | None = None,
        language: str | None = None,
        query: str | None = None,
    ) -> list[VoiceIdentity]:
        with _elevenlabs_client(credentials) as http:
            payload, _ = _request_json(http, "GET", "/voices")
        rows = payload.get("voices") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise ProviderError("ElevenLabs returned an unexpected voices response.", "PROVIDER_UNAVAILABLE")
        norm_lang = normalize_language_code(language).split("-")[0].lower() if language else None
        q = query.strip().lower() if query else None
        voices: list[VoiceIdentity] = []
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("voice_id"), str):
                continue
            vid = row["voice_id"]
            name = str(row.get("name") or vid)
            category = str(row.get("category") or "")
            raw_labels = row.get("labels") if isinstance(row.get("labels"), dict) else {}
            verified_meta = {
                str(k): str(v)
                for k, v in raw_labels.items()
                if isinstance(k, str) and isinstance(v, (str, int, float)) and str(v).strip()
            }
            if category:
                verified_meta["category"] = category
            verified_langs = row.get("verified_languages") if isinstance(row.get("verified_languages"), list) else []
            lang_codes: list[str] = []
            locales: list[str] = []
            compat_models: list[str] = []
            for item in verified_langs:
                if not isinstance(item, dict):
                    continue
                if isinstance(item.get("language"), str) and item["language"] not in lang_codes:
                    lang_codes.append(item["language"].lower())
                if isinstance(item.get("locale"), str) and item["locale"] not in locales:
                    locales.append(item["locale"])
                if isinstance(item.get("model_id"), str) and item["model_id"] not in compat_models:
                    compat_models.append(item["model_id"])
            if not compat_models and isinstance(row.get("high_quality_base_model_ids"), list):
                compat_models = [str(m) for m in row["high_quality_base_model_ids"] if isinstance(m, str)]
            if model_id and compat_models and model_id not in compat_models:
                # ElevenLabs multilingual models generally support voices even when verified_languages omits a model,
                # so only filter strictly when high_quality_base_model_ids explicitly restricts it.
                pass
            if norm_lang and lang_codes and norm_lang not in lang_codes:
                continue
            if q and q not in name.lower() and q not in vid.lower() and not any(q in v.lower() for v in verified_meta.values()):
                continue
            preview_url = row.get("preview_url") if isinstance(row.get("preview_url"), str) else None
            is_custom = category in {"cloned", "generated", "professional"}
            voices.append(
                VoiceIdentity(
                    provider_id=self.provider_id,
                    voice_id=vid,
                    name=name,
                    compatible_models=tuple(compat_models),
                    languages=tuple(lang_codes),
                    locales=tuple(locales),
                    is_custom=is_custom,
                    custom_kind=category if is_custom else None,
                    preview_url=preview_url,
                    preview_available=bool(preview_url),
                    verified_metadata=verified_meta,
                    source="elevenlabs_account_voices",
                )
            )
        return voices

    def get_voice(self, voice_id: str, credentials: dict[str, Any]) -> VoiceIdentity:
        safe_vid = path_segment(voice_id, "voice ID")
        with _elevenlabs_client(credentials) as http:
            row, _ = _request_json(http, "GET", f"/voices/{safe_vid}")
        if not isinstance(row, dict) or not row.get("voice_id"):
            raise ProviderError("ElevenLabs voice could not be retrieved.", "VOICE_NOT_FOUND")
        raw_labels = row.get("labels") if isinstance(row.get("labels"), dict) else {}
        verified_meta = {
            str(k): str(v)
            for k, v in raw_labels.items()
            if isinstance(k, str) and isinstance(v, (str, int, float)) and str(v).strip()
        }
        category = str(row.get("category") or "")
        if category:
            verified_meta["category"] = category
        verified_langs = row.get("verified_languages") if isinstance(row.get("verified_languages"), list) else []
        lang_codes = tuple(dict.fromkeys(
            str(item["language"]).lower()
            for item in verified_langs
            if isinstance(item, dict) and isinstance(item.get("language"), str)
        ))
        compat_models = tuple(dict.fromkeys(
            str(item["model_id"])
            for item in verified_langs
            if isinstance(item, dict) and isinstance(item.get("model_id"), str)
        ))
        return VoiceIdentity(
            provider_id=self.provider_id,
            voice_id=str(row["voice_id"]),
            name=str(row.get("name") or row["voice_id"]),
            compatible_models=compat_models,
            languages=lang_codes,
            is_custom=category in {"cloned", "generated", "professional"},
            custom_kind=category or None,
            preview_url=row.get("preview_url") if isinstance(row.get("preview_url"), str) else None,
            preview_available=bool(row.get("preview_url")),
            verified_metadata=verified_meta,
            source="elevenlabs_account_voices",
        )

    def validate_compatibility(
        self,
        model_id: str | None,
        voice_id: str,
        config: VoiceConfiguration | None,
        credentials: dict[str, Any],
    ) -> tuple[str, VoiceIdentity]:
        models = self.list_models(credentials)
        if not models:
            raise ProviderError("No ElevenLabs TTS models are available on this account.", "MODEL_UNAVAILABLE")
        effective_model_id = model_id or (
            "eleven_multilingual_v2"
            if any(m.model_id == "eleven_multilingual_v2" for m in models)
            else models[0].model_id
        )
        model_info = next((m for m in models if m.model_id == effective_model_id), None)
        if model_info is None:
            raise ProviderError(f"Model '{effective_model_id}' is not enabled on this ElevenLabs account.", "MODEL_UNAVAILABLE")
        voice = self.get_voice(voice_id, credentials)
        if config:
            lang = normalize_language_code(config.language).split("-")[0].lower()
            if model_info.languages and lang not in {code.lower() for code in model_info.languages}:
                raise ProviderError(
                    f"Language '{config.language}' is unsupported by ElevenLabs model '{effective_model_id}'.",
                    "LANGUAGE_UNSUPPORTED",
                )
            if config.pitch is not None:
                raise ProviderError("ElevenLabs does not support semitone pitch shifting.", "UNSUPPORTED_CAPABILITY")
        return effective_model_id, voice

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
                "reason": "Configure an ElevenLabs API key in Connections.",
                "verification": layers,
                "last_verified_at": None,
            }
        if not probe:
            return base | {
                "status": "untested",
                "reason": "API key stored. Run a connection test to verify subscription, models, and voices.",
                "verification": layers,
                "last_verified_at": None,
            }
        now_iso = datetime.now(UTC).isoformat()
        try:
            with _elevenlabs_client(credentials) as http:
                sub, _ = _request_json(http, "GET", "/user/subscription")
            layers["auth_verified"] = True
            models = self.list_models(credentials)
            layers["models_accessible"] = bool(models)
            voices = self.list_voices(credentials)
            layers["voice_discovery_ok"] = bool(voices)
            quota = {
                "tier": sub.get("tier") if isinstance(sub, dict) else None,
                "character_count": sub.get("character_count") if isinstance(sub, dict) else None,
                "character_limit": sub.get("character_limit") if isinstance(sub, dict) else None,
                "can_use_instant_voice_cloning": bool(sub.get("can_use_instant_voice_cloning")) if isinstance(sub, dict) else False,
                "can_use_professional_voice_cloning": bool(sub.get("can_use_professional_voice_cloning")) if isinstance(sub, dict) else False,
            }
            if not models or not voices:
                return base | {
                    "status": "missing_permission",
                    "reason": "Authentication succeeded, but TTS models or voices were unavailable on this account.",
                    "models": [m.to_dict() for m in models],
                    "voices_count": len(voices),
                    "quota": quota,
                    "verification": layers,
                    "last_verified_at": now_iso,
                }
            return base | {
                "status": "ready",
                "reason": f"Verified ElevenLabs ({quota.get('tier') or 'account'}): {len(models)} models and {len(voices)} accessible voices.",
                "models": [m.to_dict() for m in models],
                "voices_count": len(voices),
                "quota": quota,
                "supports": base["supports"] | {
                    "custom_voices": quota["can_use_instant_voice_cloning"] or quota["can_use_professional_voice_cloning"],
                },
                "verification": layers,
                "last_verified_at": now_iso,
            }
        except ProviderError as err:
            status = (
                "not_connected"
                if err.code == "AUTH_REQUIRED"
                else "missing_permission"
                if err.code in {"API_PERMISSION_DENIED", "QUOTA_EXCEEDED"}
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
        voice = self.get_voice(voice_id, credentials)
        if voice.preview_url and not confirm_paid_preview:
            audio_bytes, mime = ssrf_safe_preview_download(voice.preview_url)
            with TemporaryDirectory(prefix="avs-el-preview-") as tmp:
                wav_dest = Path(tmp) / "preview.wav"
                ext = "mp3" if "mpeg" in mime or "mp3" in mime else "wav"
                if ext == "wav":
                    wav_dest.write_bytes(audio_bytes)
                else:
                    _decode_audio_bytes_to_wav(audio_bytes, "mp3", wav_dest)
                meta = wav_metadata(wav_dest)
                return SpeechAuditionResult(
                    audio_bytes=wav_dest.read_bytes(),
                    mime="audio/wav",
                    duration_seconds=meta["duration_seconds"],
                    sample_rate=meta["sample_rate"],
                    provider_id=self.provider_id,
                    model_id=model_id,
                    voice_id=voice.voice_id,
                    origin=f"elevenlabs_preview:{voice.voice_id}",
                    is_paid=False,
                    estimated_cost_usd=0.0,
                    cost_basis="observed",
                    notice="Official ElevenLabs voice preview sample.",
                )

        effective_model, voice = self.validate_compatibility(model_id, voice_id, config, credentials)
        sample_text = text.strip()[:MAX_AUDITION_TEXT_CHARS]
        estimate = estimate_speech_cost(self.provider_id, effective_model, text=sample_text, is_preview=True)
        if not confirm_paid_preview:
            raise ProviderError(
                "This voice has no free preview sample or custom text was requested. Confirm paid preview generation.",
                "PAID_PREVIEW_CONFIRMATION_REQUIRED",
            )
        with TemporaryDirectory(prefix="avs-el-paid-preview-") as tmp:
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
                notice="Generated via authorized ElevenLabs TTS preview.",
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
        if not requested_voice:
            raise ProviderError("Select an ElevenLabs voice before synthesizing.", "VOICE_NOT_FOUND")
        effective_model, voice = self.validate_compatibility(
            model_id or (config.model_id if config else None),
            requested_voice,
            config,
            creds,
        )
        safe_vid = path_segment(voice.voice_id, "voice ID")
        payload: dict[str, Any] = {
            "text": text,
            "model_id": effective_model,
        }
        voice_settings: dict[str, Any] = {}
        if config:
            if config.stability is not None:
                voice_settings["stability"] = config.stability
            if config.similarity_boost is not None:
                voice_settings["similarity_boost"] = config.similarity_boost
            if config.expressiveness is not None:
                voice_settings["style"] = config.expressiveness
            if config.speaking_rate is not None:
                voice_settings["speed"] = max(0.7, min(1.2, config.speaking_rate))
            if config.language:
                lang = normalize_language_code(config.language).split("-")[0].lower()
                if "flash" in effective_model or "turbo" in effective_model or "v2_5" in effective_model:
                    payload["language_code"] = lang
            if config.pronunciation_dictionary_id:
                parts = config.pronunciation_dictionary_id.split(":", 1)
                locator = {"pronunciation_dictionary_id": parts[0]}
                if len(parts) == 2 and parts[1]:
                    locator["version_id"] = parts[1]
                payload["pronunciation_dictionary_locators"] = [locator]
        if voice_settings:
            payload["voice_settings"] = voice_settings

        word_timings: list[dict[str, Any]] = []
        timing_source = "interpolated_fallback"
        headers_out: httpx.Headers | None = None
        decoded_fmt = "pcm_24000"
        audio_bytes: bytes | None = None

        with _elevenlabs_client(creds) as http:
            try:
                resp_json, headers_out = _request_json(
                    http,
                    "POST",
                    f"/text-to-speech/{safe_vid}/with-timestamps",
                    params={"output_format": "pcm_24000"},
                    json=payload,
                )
            except ProviderError as err:
                if err.code not in {"API_PERMISSION_DENIED", "INVALID_PROVIDER_CONFIGURATION"}:
                    raise
                # Lower-tier plans may restrict PCM output; retry standard MP3 with timestamps.
                decoded_fmt = "mp3"
                resp_json, headers_out = _request_json(
                    http,
                    "POST",
                    f"/text-to-speech/{safe_vid}/with-timestamps",
                    params={"output_format": "mp3_44100_128"},
                    json=payload,
                )

        if not isinstance(resp_json, dict) or not isinstance(resp_json.get("audio_base64"), str):
            raise ProviderError("ElevenLabs response omitted audio bytes.", "INVALID_AUDIO_RESPONSE")
        try:
            audio_bytes = base64.b64decode(resp_json["audio_base64"], validate=True)
        except ValueError as exc:
            raise ProviderError("ElevenLabs returned malformed base64 audio.", "INVALID_AUDIO_RESPONSE") from exc
        _decode_audio_bytes_to_wav(audio_bytes, decoded_fmt, destination)
        meta = wav_metadata(destination)

        alignment = resp_json.get("normalized_alignment") or resp_json.get("alignment")
        if isinstance(alignment, dict):
            chars = alignment.get("characters")
            starts = alignment.get("character_start_times_seconds")
            ends = alignment.get("character_end_times_seconds")
            if isinstance(chars, list) and isinstance(starts, list) and isinstance(ends, list):
                word_timings = character_alignment_to_words(chars, starts, ends)
                if word_timings:
                    timing_source = "provider_alignment"
        if not word_timings:
            word_timings = interpolated_word_timings(text, meta["duration_seconds"])

        char_cost = None
        if headers_out is not None:
            raw_cc = headers_out.get("character-cost") or headers_out.get("x-character-count")
            if raw_cc and raw_cc.isdigit():
                char_cost = int(raw_cc)
        usage = {
            "characters": char_cost if char_cost is not None else len(text),
            "audio_seconds": meta["duration_seconds"],
            "output_format": decoded_fmt,
        }
        req_id = headers_out.get("request-id") if headers_out is not None else None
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
            origin=f"elevenlabs:{effective_model}",
            license_note="ElevenLabs API generated narration audio; ElevenLabs terms apply.",
            transcript=text,
            word_timings=word_timings,
            timing_source=timing_source,
            usage=usage,
            cost_usd=cost_usd,
            cost_basis=cost_basis,
            request_id=req_id,
        )

    def design_voice(
        self,
        credentials: dict[str, Any],
        *,
        name: str,
        voice_description: str,
        sample_text: str,
    ) -> dict[str, Any]:
        """Generate a synthetic voice via ElevenLabs Voice Design and save to account library."""
        with _elevenlabs_client(credentials) as http:
            preview_resp, _ = _request_json(
                http,
                "POST",
                "/text-to-voice/design",
                json={
                    "voice_description": voice_description[:1000],
                    "text": sample_text[:500],
                },
            )
            previews = preview_resp.get("previews") if isinstance(preview_resp, dict) else None
            if not isinstance(previews, list) or not previews:
                raise ProviderError("ElevenLabs Voice Design returned no generated voice previews.", "PROVIDER_UNAVAILABLE")
            generated_id = previews[0].get("generated_voice_id")
            if not isinstance(generated_id, str) or not generated_id:
                raise ProviderError("ElevenLabs Voice Design omitted generated_voice_id.", "PROVIDER_UNAVAILABLE")
            created, _ = _request_json(
                http,
                "POST",
                "/text-to-voice",
                json={
                    "voice_name": name[:100],
                    "voice_description": voice_description[:1000],
                    "generated_voice_id": generated_id,
                },
            )
        return {
            "provider_voice_id": str(created.get("voice_id") or generated_id),
            "name": name,
            "kind": "voice_design",
        }

    def create_voice_clone(
        self,
        credentials: dict[str, Any],
        *,
        name: str,
        description: str,
        audio_sample_bytes: bytes,
        filename: str = "sample.wav",
    ) -> dict[str, Any]:
        """Create an instant voice clone only after upstream consent verification."""
        with _elevenlabs_client(credentials) as http:
            sub, _ = _request_json(http, "GET", "/user/subscription")
            if not isinstance(sub, dict) or not sub.get("can_use_instant_voice_cloning"):
                raise ProviderError(
                    "Instant voice cloning is not enabled on this ElevenLabs subscription.",
                    "API_PERMISSION_DENIED",
                )
            data = {"name": name[:100], "description": description[:500]}
            files = [("files", (filename, audio_sample_bytes, "audio/wav"))]
            created, _ = _request_json(http, "POST", "/voices/add", data=data, files=files)
        vid = created.get("voice_id") if isinstance(created, dict) else None
        if not isinstance(vid, str) or not vid:
            raise ProviderError("ElevenLabs voice cloning did not return a voice_id.", "PROVIDER_UNAVAILABLE")
        return {"provider_voice_id": vid, "name": name, "kind": "voice_clone"}

    def delete_voice(self, credentials: dict[str, Any], voice_id: str) -> None:
        safe_vid = path_segment(voice_id, "voice ID")
        with _elevenlabs_client(credentials) as http:
            _request_json(http, "DELETE", f"/voices/{safe_vid}")
