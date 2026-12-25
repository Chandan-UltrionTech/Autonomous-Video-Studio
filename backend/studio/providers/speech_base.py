"""Unified speech provider contracts, capability declarations, and audio helpers."""

from __future__ import annotations

import ipaddress
import re
import socket
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from studio import spending

from .http import ProviderError

SPEECH_OUTPUT_RATE = 48_000
MAX_AUDITION_TEXT_CHARS = 180
MAX_PREVIEW_DOWNLOAD_BYTES = 2 * 1024 * 1024
ALLOWED_PREVIEW_HOSTS = (
    "api.elevenlabs.io",
    "storage.googleapis.com",
    "cdn.elevenlabs.io",
)
_LANG_RE = re.compile(r"^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,2}$")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/@+-]{0,199}$")


class StrictSpeechModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SpeakerCastEntry(StrictSpeechModel):
    speaker_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    label: str | None = Field(default=None, max_length=120)
    provider_id: str = Field(min_length=1, max_length=40)
    model_id: str | None = Field(default=None, max_length=160)
    voice_id: str = Field(min_length=1, max_length=200)
    language: str = Field(default="en", min_length=2, max_length=30)
    style: str | None = Field(default=None, max_length=80)
    emotion: str | None = Field(default=None, max_length=80)
    speaking_rate: float | None = Field(default=None, ge=0.5, le=2.0)
    pitch: float | None = Field(default=None, ge=-12.0, le=12.0)


class VoiceConfiguration(StrictSpeechModel):
    """Separates speech provider, speech model, voice identity, and delivery configuration."""

    provider_id: str = Field(min_length=1, max_length=40)
    model_id: str | None = Field(default=None, max_length=160)
    voice_id: str = Field(min_length=1, max_length=200)
    language: str = Field(default="en", min_length=2, max_length=30)
    locale: str | None = Field(default=None, max_length=30)
    style: str | None = Field(default=None, max_length=80)
    emotion: str | None = Field(default=None, max_length=80)
    delivery_instructions: str | None = Field(default=None, max_length=400)
    speaking_rate: float | None = Field(default=None, ge=0.5, le=2.0)
    pitch: float | None = Field(default=None, ge=-12.0, le=12.0)
    stability: float | None = Field(default=None, ge=0.0, le=1.0)
    similarity_boost: float | None = Field(default=None, ge=0.0, le=1.0)
    expressiveness: float | None = Field(default=None, ge=0.0, le=1.0)
    pause_ms: int | None = Field(default=None, ge=0, le=3000)
    output_format: Literal["wav_48k_mono", "wav_24k_mono", "pcm_24k", "mp3"] = "wav_48k_mono"
    pronunciations: dict[str, str] = Field(default_factory=dict, max_length=64)
    pronunciation_dictionary_id: str | None = Field(default=None, max_length=160)
    custom_voice_record_id: str | None = Field(default=None, max_length=36)
    speaker_assignments: dict[str, SpeakerCastEntry] = Field(default_factory=dict, max_length=12)

    @field_validator("voice_id")
    @classmethod
    def check_voice_id(cls, value: str) -> str:
        if not _SAFE_ID_RE.fullmatch(value):
            raise ValueError("Voice identifier contains unsupported characters.")
        return value

    @field_validator("language")
    @classmethod
    def check_language(cls, value: str) -> str:
        normalized = value.strip()
        if not _LANG_RE.fullmatch(normalized) and normalized.lower() not in {
            "english", "hindi", "spanish", "french", "japanese", "german", "mandarin", "portuguese",
        }:
            raise ValueError("Use a valid BCP-47 language code or supported language name.")
        return normalized

    @field_validator("pronunciations")
    @classmethod
    def check_pronunciations(cls, value: dict[str, str]) -> dict[str, str]:
        cleaned: dict[str, str] = {}
        for key, target in value.items():
            k = key.strip()
            v = target.strip()
            if not k or not v or len(k) > 100 or len(v) > 120:
                raise ValueError("Pronunciation entries must be 1-100 characters.")
            cleaned[k] = v
        return cleaned


@dataclass(frozen=True)
class SpeechModelInfo:
    model_id: str
    name: str
    provider_id: str
    languages: tuple[str, ...] = ()
    locales: tuple[str, ...] = ()
    synthesis_modes: tuple[str, ...] = ("file",)
    supports_multi_speaker: bool = False
    supports_word_timing: bool = False
    supports_pronunciation_dict: bool = False
    supports_ssml: bool = False
    supports_delivery_controls: tuple[str, ...] = ()
    supported_output_formats: tuple[str, ...] = ("wav_24k_mono",)
    max_input_chars: int | None = None
    deprecated: bool = False
    deprecation_notice: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "id": self.model_id,
            "name": self.name,
            "provider_id": self.provider_id,
            "languages": list(self.languages),
            "locales": list(self.locales),
            "synthesis_modes": list(self.synthesis_modes),
            "supports_multi_speaker": self.supports_multi_speaker,
            "supports_word_timing": self.supports_word_timing,
            "supports_pronunciation_dict": self.supports_pronunciation_dict,
            "supports_ssml": self.supports_ssml,
            "supports_delivery_controls": list(self.supports_delivery_controls),
            "supported_output_formats": list(self.supported_output_formats),
            "max_input_chars": self.max_input_chars,
            "deprecated": self.deprecated,
            "deprecation_notice": self.deprecation_notice,
        }


@dataclass(frozen=True)
class VoiceIdentity:
    provider_id: str
    voice_id: str
    name: str
    compatible_models: tuple[str, ...] = ()
    languages: tuple[str, ...] = ()
    locales: tuple[str, ...] = ()
    is_custom: bool = False
    custom_kind: str | None = None
    preview_url: str | None = None
    preview_available: bool = False
    verified_metadata: dict[str, Any] = field(default_factory=dict)
    styles: tuple[str, ...] = ()
    source: str = "provider_catalog"

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "voice_id": self.voice_id,
            "name": self.name,
            "compatible_models": list(self.compatible_models),
            "languages": list(self.languages),
            "locales": list(self.locales),
            "is_custom": self.is_custom,
            "custom_kind": self.custom_kind,
            "preview_available": self.preview_available or bool(self.preview_url),
            "has_free_preview": bool(self.preview_url) or self.provider_id in {"local_system", "self_hosted_kokoro", "edge_tts"},
            "verified_metadata": dict(self.verified_metadata),
            "styles": list(self.styles),
            "source": self.source,
        }


@dataclass(frozen=True)
class SpeechAuditionResult:
    audio_bytes: bytes
    mime: str
    duration_seconds: float
    sample_rate: int
    provider_id: str
    model_id: str | None
    voice_id: str
    origin: str
    is_paid: bool
    estimated_cost_usd: float | None
    cost_basis: str
    cached: bool = False
    nondeterministic: bool = False
    notice: str | None = None


@dataclass(frozen=True)
class SpeechSynthesisResult:
    audio_path: Path
    duration_seconds: float
    sample_rate: int
    channels: int
    codec: str
    provider_id: str
    model_id: str
    voice_id: str
    origin: str
    license_note: str
    transcript: str
    word_timings: list[dict[str, Any]]
    timing_source: str
    usage: dict[str, Any]
    cost_usd: float | None
    cost_basis: str
    request_id: str | None = None
    warnings: list[str] = field(default_factory=list)


class SpeechAdapter(Protocol):
    provider_id: str
    label: str
    auth_type: str
    documentation_url: str

    def capabilities(self) -> dict[str, Any]: ...
    def validate_connection(self, credentials: dict[str, Any], *, probe: bool = True) -> dict[str, Any]: ...
    def list_models(self, credentials: dict[str, Any]) -> list[SpeechModelInfo]: ...
    def describe_model(self, model_id: str, credentials: dict[str, Any]) -> SpeechModelInfo: ...
    def list_voices(
        self,
        credentials: dict[str, Any],
        *,
        model_id: str | None = None,
        language: str | None = None,
        query: str | None = None,
    ) -> list[VoiceIdentity]: ...
    def get_voice(self, voice_id: str, credentials: dict[str, Any]) -> VoiceIdentity: ...
    def validate_compatibility(
        self,
        model_id: str | None,
        voice_id: str,
        config: VoiceConfiguration | None,
        credentials: dict[str, Any],
    ) -> tuple[str, VoiceIdentity]: ...
    def generate_audition(
        self,
        voice_id: str,
        model_id: str | None,
        config: VoiceConfiguration | None,
        credentials: dict[str, Any],
        text: str,
        *,
        confirm_paid_preview: bool = False,
    ) -> SpeechAuditionResult: ...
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
    ) -> SpeechSynthesisResult: ...


def write_pcm_wav(pcm: bytes, destination: Path, *, sample_rate: int = 24_000, channels: int = 1, sampwidth: int = 2) -> None:
    if len(pcm) < sampwidth * channels or len(pcm) % (sampwidth * channels) != 0:
        raise ProviderError("The speech provider returned invalid PCM audio bytes.", "INVALID_AUDIO_RESPONSE")
    with wave.open(str(destination), "wb") as wav:
        wav.setparams((channels, sampwidth, sample_rate, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)


def wav_metadata(path: Path) -> dict[str, Any]:
    try:
        with wave.open(str(path), "rb") as wav:
            frames = wav.getnframes()
            rate = wav.getframerate()
            channels = wav.getnchannels()
            sampwidth = wav.getsampwidth()
            if frames <= 0 or rate <= 0:
                raise ProviderError("Generated WAV file is empty.", "INVALID_AUDIO_RESPONSE")
            return {
                "duration_seconds": round(frames / float(rate), 4),
                "sample_rate": rate,
                "channels": channels,
                "sampwidth": sampwidth,
                "codec": f"pcm_s{sampwidth * 8}le",
            }
    except (wave.Error, EOFError, OSError) as exc:
        raise ProviderError("Generated audio is not a valid WAV file.", "INVALID_AUDIO_RESPONSE") from exc


def character_alignment_to_words(
    characters: list[str],
    starts: list[float],
    ends: list[float],
) -> list[dict[str, Any]]:
    """Aggregate character-level alignment arrays into word-level timing spans."""
    if not characters or len(characters) != len(starts) or len(characters) != len(ends):
        return []
    words: list[dict[str, Any]] = []
    current_chars: list[str] = []
    word_start: float | None = None
    word_end: float | None = None
    for ch, s, e in zip(characters, starts, ends):
        if ch.isspace():
            if current_chars and word_start is not None and word_end is not None:
                words.append({
                    "word": "".join(current_chars),
                    "start_seconds": round(float(word_start), 4),
                    "end_seconds": round(float(word_end), 4),
                    "source": "provider_alignment",
                })
            current_chars = []
            word_start = word_end = None
            continue
        if word_start is None:
            word_start = float(s)
        word_end = float(e)
        current_chars.append(ch)
    if current_chars and word_start is not None and word_end is not None:
        words.append({
            "word": "".join(current_chars),
            "start_seconds": round(float(word_start), 4),
            "end_seconds": round(float(word_end), 4),
            "source": "provider_alignment",
        })
    return words


def interpolated_word_timings(text: str, duration_seconds: float) -> list[dict[str, Any]]:
    """Fallback proportional word timings when a provider does not emit word alignment."""
    tokens = [tok for tok in text.split() if tok]
    if not tokens or duration_seconds <= 0:
        return []
    weights = [max(1, len(re.sub(r"\W+", "", tok))) for tok in tokens]
    total = sum(weights)
    cursor = 0.0
    result: list[dict[str, Any]] = []
    for tok, w in zip(tokens, weights):
        span = (w / total) * duration_seconds
        end = min(duration_seconds, cursor + span)
        result.append({
            "word": tok,
            "start_seconds": round(cursor, 4),
            "end_seconds": round(end, 4),
            "source": "interpolated_fallback",
        })
        cursor = end
    return result


def parse_pcm_mime_rate(mime_type: str | None, default_rate: int = 24_000) -> int:
    if not mime_type:
        return default_rate
    match = re.search(r"(?:^|[;\s])rate=(\d{4,6})\b", mime_type, re.IGNORECASE)
    if match:
        rate = int(match.group(1))
        if 8_000 <= rate <= 96_000:
            return rate
    return default_rate


def normalize_language_code(value: str | None) -> str:
    if not value:
        return "en"
    aliases = {
        "english": "en",
        "hindi": "hi",
        "spanish": "es",
        "french": "fr",
        "japanese": "ja",
        "german": "de",
        "mandarin": "zh",
        "chinese": "zh",
        "portuguese": "pt",
        "tamil": "ta",
        "telugu": "te",
        "bengali": "bn",
        "marathi": "mr",
        "gujarati": "gu",
        "kannada": "kn",
        "malayalam": "ml",
        "punjabi": "pa",
    }
    cleaned = value.strip().replace("_", "-")
    return aliases.get(cleaned.lower(), cleaned)


def validate_preview_url(url: str, allowed_hosts: tuple[str, ...] = ALLOWED_PREVIEW_HOSTS) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ProviderError("The preview URL uses an unsupported scheme or authority.", "UNSAFE_PROVIDER_CONFIGURATION")
    host = parts.hostname.lower()
    if host not in allowed_hosts and not any(host.endswith(f".{h}") for h in allowed_hosts):
        raise ProviderError("The preview URL host is outside the verified provider CDN allowlist.", "UNSAFE_PROVIDER_CONFIGURATION")
    return url


def ssrf_safe_preview_download(
    url: str,
    *,
    allowed_hosts: tuple[str, ...] = ALLOWED_PREVIEW_HOSTS,
    max_bytes: int = MAX_PREVIEW_DOWNLOAD_BYTES,
) -> tuple[bytes, str]:
    safe_url = validate_preview_url(url, allowed_hosts)
    with spending.http_client(timeout=httpx.Timeout(20, connect=8), follow_redirects=False, trust_env=False) as http:
        try:
            with http.stream("GET", safe_url) as response:
                if not response.is_success:
                    raise ProviderError(f"Voice preview could not be fetched (HTTP {response.status_code}).", "PROVIDER_UNAVAILABLE")
                chunks = bytearray()
                for chunk in response.iter_bytes(chunk_size=32_768):
                    chunks.extend(chunk)
                    if len(chunks) > max_bytes:
                        raise ProviderError("Voice preview exceeded maximum allowed size.", "ARTIFACT_TOO_LARGE")
                mime = (response.headers.get("content-type") or "audio/mpeg").split(";")[0].strip().lower()
                if not mime.startswith("audio/") and mime != "application/octet-stream":
                    raise ProviderError("Voice preview returned an unexpected content type.", "INVALID_AUDIO_RESPONSE")
                return bytes(chunks), mime
        except httpx.RequestError as exc:
            raise ProviderError("Could not reach the voice preview host.", "PROVIDER_UNAVAILABLE", True) from exc


def validate_allowlisted_endpoint(endpoint_url: str, allowlist: list[str]) -> str:
    """Validate a self-hosted TTS endpoint against operator-configured allowlist and SSRF guards."""
    raw = endpoint_url.strip().rstrip("/")
    parts = urlsplit(raw)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        raise ProviderError("Self-hosted endpoint must be a valid http or https URL without credentials.", "UNSAFE_PROVIDER_CONFIGURATION")
    if parts.query or parts.fragment or (parts.path and parts.path != ""):
        raise ProviderError("Self-hosted endpoint must be a base origin without path, query, or fragment.", "UNSAFE_PROVIDER_CONFIGURATION")
    host = parts.hostname.lower()
    if host in {"metadata.google.internal", "169.254.169.254"}:
        raise ProviderError("Cloud metadata endpoints are blocked.", "UNSAFE_PROVIDER_CONFIGURATION")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local:
            raise ProviderError("Link-local endpoints are blocked.", "UNSAFE_PROVIDER_CONFIGURATION")
    except ValueError:
        try:
            for info in socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM):
                addr = ipaddress.ip_address(info[4][0])
                if addr.is_link_local:
                    raise ProviderError("Endpoint resolves to a blocked link-local address.", "UNSAFE_PROVIDER_CONFIGURATION")
        except OSError:
            pass
    canonical_origin = f"{parts.scheme}://{host}" + (f":{parts.port}" if parts.port else "")
    normalized_allowlist = {item.strip().rstrip("/").lower() for item in allowlist if item.strip()}
    if not normalized_allowlist or canonical_origin.lower() not in normalized_allowlist:
        raise ProviderError(
            "Self-hosted endpoint is not in STUDIO_SELF_HOSTED_TTS_ALLOWLIST.",
            "UNSAFE_PROVIDER_CONFIGURATION",
        )
    return canonical_origin
