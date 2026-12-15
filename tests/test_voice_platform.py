"""Unit and provider-adapter tests for the multi-provider voice & audio platform."""

from __future__ import annotations

import base64
import io
import json
import math
import shutil
import struct
import wave
from pathlib import Path

import httpx
import pytest
from studio.contracts import ConnectionInput, CreateVideo
from studio.media.audio_qa import analyze_audio_stem, validate_narration_inventory
from studio.media.tts_broker import synthesize_narration_stems
from studio.providers.http import ProviderError
from studio.providers.speech_base import (
    VoiceConfiguration,
    character_alignment_to_words,
    validate_allowlisted_endpoint,
)
from studio.providers.speech_elevenlabs import ElevenLabsAdapter
from studio.providers.speech_extra import AzureSpeechAdapter, CartesiaAdapter, DeepgramAdapter
from studio.providers.speech_gemini import GeminiTTSAdapter
from studio.providers.speech_pricing import estimate_speech_cost, observed_speech_cost
from studio.providers.speech_registry import get_speech_adapter, speech_readiness
from studio.providers.speech_selfhosted import SelfHostedKokoroAdapter


def _wav_bytes(duration_s: float = 0.4, rate: int = 24_000, amp: int = 4000, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    nframes = max(1, int(duration_s * rate))
    with wave.open(buf, "wb") as w:
        w.setparams((channels, 2, rate, 0, "NONE", "not compressed"))
        frames = bytearray()
        for i in range(nframes):
            sample = int(amp * math.sin(2 * math.pi * 440.0 * (i / rate)))
            for _ in range(channels):
                frames.extend(struct.pack("<h", sample))
        w.writeframes(bytes(frames))
    return buf.getvalue()


def _pcm_bytes(duration_s: float = 0.4, rate: int = 24_000, amp: int = 4000) -> bytes:
    nframes = max(1, int(duration_s * rate))
    return b"".join(struct.pack("<h", int(amp * math.sin(2 * math.pi * 440.0 * (i / rate)))) for i in range(nframes))


@pytest.fixture
def mock_httpx(monkeypatch):
    original_client = httpx.Client

    def install(handler):
        monkeypatch.setattr(
            httpx,
            "Client",
            lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs),
        )

    return install


def test_speech_capability_declarations_and_compatibility():
    for pid in (
        "openai_realtime",
        "elevenlabs",
        "gemini_tts",
        "azure_speech",
        "cartesia",
        "deepgram",
        "self_hosted_kokoro",
        "local_system",
    ):
        adapter = get_speech_adapter(pid)
        caps = adapter.capabilities()
        assert caps["provider_id"] == pid
        assert caps["stage"] == "speech"
        assert isinstance(caps["supports"], dict)

    # Disconnected probes make zero network calls
    report = speech_readiness("elevenlabs", {}, probe=True)
    assert report["status"] == "not_connected"
    assert report["verification"]["credentials_present"] is False

    # OpenAI Realtime rejects retiring legacy speech models and unsupported pitch
    openai_adapter = get_speech_adapter("openai_realtime")
    with pytest.raises(ProviderError, match="unsupported or retiring"):
        openai_adapter.validate_compatibility("tts-1", "marin", None, {})
    with pytest.raises(ProviderError, match="pitch"):
        openai_adapter.validate_compatibility(
            "gpt-realtime-2.1-mini",
            "marin",
            VoiceConfiguration(provider_id="openai_realtime", voice_id="marin", pitch=2.0),
            {},
        )


def test_elevenlabs_discovery_timestamps_audition_and_errors(tmp_path, mock_httpx):
    requests_seen: list[tuple[str, str]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        requests_seen.append((req.method, str(req.url)))
        if req.url.host == "storage.googleapis.com":
            return httpx.Response(200, content=_wav_bytes(0.5, 48_000), headers={"content-type": "audio/wav"})
        if req.headers.get("xi-api-key") != "el-key":
            return httpx.Response(401, json={"detail": "Invalid API key"})
        if req.url.path == "/v1/user/subscription":
            return httpx.Response(200, json={
                "tier": "creator",
                "character_count": 1000,
                "character_limit": 100_000,
                "can_use_instant_voice_cloning": True,
            })
        if req.url.path == "/v1/models":
            return httpx.Response(200, json=[
                {
                    "model_id": "eleven_multilingual_v2",
                    "name": "Eleven Multilingual v2",
                    "can_do_text_to_speech": True,
                    "can_use_style": True,
                    "languages": [{"language_id": "en"}, {"language_id": "hi"}],
                    "max_characters_request_subscribed_user": 5000,
                }
            ])
        if req.url.path == "/v1/voices":
            return httpx.Response(200, json={
                "voices": [
                    {
                        "voice_id": "v_account_1",
                        "name": "Aarav Studio",
                        "category": "premade",
                        "labels": {"accent": "indian"},
                        "preview_url": "https://storage.googleapis.com/eleven-public-prod/previews/aarav.wav",
                        "verified_languages": [{"language": "en", "locale": "en-IN", "model_id": "eleven_multilingual_v2"}],
                    }
                ]
            })
        if req.url.path == "/v1/voices/v_account_1":
            return httpx.Response(200, json={
                "voice_id": "v_account_1",
                "name": "Aarav Studio",
                "category": "premade",
                "labels": {"accent": "indian"},
                "preview_url": "https://storage.googleapis.com/eleven-public-prod/previews/aarav.wav",
                "verified_languages": [{"language": "en", "locale": "en-IN", "model_id": "eleven_multilingual_v2"}],
            })
        if req.url.path == "/v1/text-to-speech/v_account_1/with-timestamps":
            pcm = _pcm_bytes(0.5, 24_000)
            return httpx.Response(
                200,
                headers={"character-cost": "11", "request-id": "req-el-1"},
                json={
                    "audio_base64": base64.b64encode(pcm).decode(),
                    "alignment": {
                        "characters": list("Hello world"),
                        "character_start_times_seconds": [0.0, 0.04, 0.08, 0.12, 0.16, 0.20, 0.24, 0.28, 0.32, 0.36, 0.40],
                        "character_end_times_seconds": [0.04, 0.08, 0.12, 0.16, 0.20, 0.24, 0.28, 0.32, 0.36, 0.40, 0.48],
                    },
                },
            )
        return httpx.Response(404)

    mock_httpx(handler)
    adapter = ElevenLabsAdapter()
    creds = {"api_key": "el-key"}

    probe = adapter.validate_connection(creds, probe=True)
    assert probe["status"] == "ready"
    assert probe["voices_count"] == 1
    assert probe["verification"]["voice_discovery_ok"] is True

    voices = adapter.list_voices(creds, language="en")
    assert len(voices) == 1
    assert voices[0].verified_metadata == {"accent": "indian", "category": "premade"}

    # Free preview uses official preview_url (0 cost)
    preview = adapter.generate_audition("v_account_1", "eleven_multilingual_v2", None, creds, "Sample")
    assert preview.is_paid is False
    assert preview.estimated_cost_usd == 0.0

    # Synthesis captures character alignment -> word timings & character usage
    out_wav = tmp_path / "el.wav"
    cfg = VoiceConfiguration(
        provider_id="elevenlabs",
        model_id="eleven_multilingual_v2",
        voice_id="v_account_1",
        language="en",
        stability=0.6,
        similarity_boost=0.8,
    )
    res = adapter.synthesize("Hello world", "Clear", out_wav, config=cfg, credentials=creds)
    assert res.timing_source == "provider_alignment"
    assert [w["word"] for w in res.word_timings] == ["Hello", "world"]
    assert res.usage["characters"] == 11
    assert res.cost_basis == "unavailable"  # never invents ElevenLabs USD price

    # Unsupported language blocked before TTS request
    bad_cfg = VoiceConfiguration(provider_id="elevenlabs", model_id="eleven_multilingual_v2", voice_id="v_account_1", language="xx")
    with pytest.raises(ProviderError, match="LANGUAGE_UNSUPPORTED|unsupported"):
        adapter.validate_compatibility("eleven_multilingual_v2", "v_account_1", bad_cfg, creds)


def test_gemini_tts_single_and_multi_speaker_and_separate_validation(tmp_path, mock_httpx):
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1beta/models":
            return httpx.Response(200, json={
                "models": [
                    {"name": "models/gemini-2.5-flash", "displayName": "Gemini 2.5 Flash"},
                    {"name": "models/gemini-2.5-flash-preview-tts", "displayName": "Gemini 2.5 Flash Preview TTS"},
                ]
            })
        if req.url.path == "/v1beta/models/gemini-2.5-flash-preview-tts:generateContent":
            body = json.loads(req.content)
            assert body["generationConfig"]["responseModalities"] == ["AUDIO"]
            pcm = _pcm_bytes(0.4, 24_000)
            return httpx.Response(
                200,
                json={
                    "candidates": [{
                        "content": {
                            "parts": [{"inlineData": {"mimeType": "audio/L16;codec=pcm;rate=24000", "data": base64.b64encode(pcm).decode()}}]
                        }
                    }],
                    "usageMetadata": {"promptTokenCount": 40, "candidatesTokenCount": 100, "totalTokenCount": 140},
                },
            )
        return httpx.Response(404)

    mock_httpx(handler)
    adapter = GeminiTTSAdapter()
    creds = {"api_key": "gem-key"}

    probe = adapter.validate_connection(creds, probe=True)
    assert probe["status"] == "ready"
    assert len(probe["models"]) == 1

    # Single-speaker synthesis
    out1 = tmp_path / "gem_single.wav"
    res1 = adapter.synthesize(
        "Fireflies glow through luciferin.",
        "Curious tone",
        out1,
        model_id="gemini-2.5-flash-preview-tts",
        voice_id="Kore",
        credentials=creds,
    )
    assert res1.sample_rate == 24_000
    assert res1.cost_basis == "observed"
    assert res1.cost_usd is not None and res1.cost_usd > 0

    # Paid preview requires explicit confirmation
    with pytest.raises(ProviderError) as exc_info:
        adapter.generate_audition("Kore", "gemini-2.5-flash-preview-tts", None, creds, "Preview line")
    assert exc_info.value.code == "PAID_PREVIEW_CONFIRMATION_REQUIRED"

    # Multi-speaker synthesis
    out2 = tmp_path / "gem_multi.wav"
    res2 = adapter.synthesize_multi_speaker(
        [("Host", "Welcome back!"), ("Guest", "Glad to be here.")],
        {"Host": "Zephyr", "Guest": "Puck"},
        "Conversational",
        out2,
        credentials=creds,
    )
    assert res2.usage["multi_speaker"] is True
    assert res2.voice_id == "Zephyr+Puck"


def test_azure_cartesia_deepgram_adapters(tmp_path, mock_httpx):
    def handler(req: httpx.Request) -> httpx.Response:
        host = req.url.host
        if host == "eastus.tts.speech.microsoft.com":
            if req.url.path == "/cognitiveservices/voices/list":
                return httpx.Response(200, json=[
                    {"ShortName": "en-US-AriaNeural", "DisplayName": "Aria", "Locale": "en-US", "Gender": "Female", "StyleList": ["cheerful"]}
                ])
            if req.url.path == "/cognitiveservices/v1":
                ssml = req.content.decode("utf-8")
                assert "en-US-AriaNeural" in ssml
                assert "&amp;" in ssml  # XML-escaped untrusted text
                return httpx.Response(200, content=_wav_bytes(0.4, 24_000))
        if host == "api.cartesia.ai":
            assert req.headers.get("Cartesia-Version")
            if req.url.path == "/voices":
                return httpx.Response(200, json={"data": [{"id": "c-voice-1", "name": "Skylar", "language": "en"}], "has_more": False})
            if req.url.path == "/tts/bytes":
                return httpx.Response(200, content=_wav_bytes(0.4, 24_000))
        if host == "api.deepgram.com":
            if req.url.path == "/v1/models":
                return httpx.Response(200, json={"tts": [{"name": "Thalia", "canonical_name": "aura-2-thalia-en", "languages": ["en"]}]})
            if req.url.path == "/v1/speak":
                return httpx.Response(200, content=_wav_bytes(0.4, 24_000), headers={"dg-char-count": "18", "dg-request-id": "dg-1"})
        return httpx.Response(404)

    mock_httpx(handler)

    az = AzureSpeechAdapter()
    az_res = az.synthesize(
        "A & B story",
        "",
        tmp_path / "az.wav",
        voice_id="en-US-AriaNeural",
        config=VoiceConfiguration(provider_id="azure_speech", voice_id="en-US-AriaNeural", style="cheerful", pitch=1.5),
        credentials={"api_key": "az-key", "region": "eastus"},
    )
    assert az_res.cost_basis == "observed" and az_res.cost_usd is not None

    ca = CartesiaAdapter()
    ca_res = ca.synthesize("Hello Cartesia", "", tmp_path / "ca.wav", voice_id="c-voice-1", credentials={"api_key": "ca-key"})
    assert ca_res.provider_id == "cartesia"

    dg = DeepgramAdapter()
    dg_res = dg.synthesize("Hello Deepgram TTS", "", tmp_path / "dg.wav", voice_id="aura-2-thalia-en", credentials={"api_key": "dg-key"})
    assert dg_res.usage["characters"] == 18
    assert dg_res.cost_basis == "observed" and dg_res.cost_usd == pytest.approx(0.00054)


def test_self_hosted_kokoro_ssrf_guards_and_synthesis(tmp_path, monkeypatch, mock_httpx):
    # Without allowlist, endpoint is blocked
    monkeypatch.delenv("STUDIO_SELF_HOSTED_TTS_ALLOWLIST", raising=False)
    with pytest.raises(ProviderError) as err:
        validate_allowlisted_endpoint("http://127.0.0.1:8880", [])
    assert err.value.code == "UNSAFE_PROVIDER_CONFIGURATION"

    # Metadata endpoint is always blocked even if someone tries
    with pytest.raises(ProviderError):
        validate_allowlisted_endpoint("http://169.254.169.254", ["http://169.254.169.254"])

    # Embedded credentials and paths are rejected
    with pytest.raises(ProviderError):
        validate_allowlisted_endpoint("http://user:pass@127.0.0.1:8880", ["http://127.0.0.1:8880"])

    monkeypatch.setenv("STUDIO_SELF_HOSTED_TTS_ALLOWLIST", "http://127.0.0.1:8880")

    def handler(req: httpx.Request) -> httpx.Response:
        assert "xi-api-key" not in req.headers
        assert req.url.host == "127.0.0.1"
        if req.url.path == "/v1/audio/voices":
            return httpx.Response(200, json={"voices": ["af_heart", "am_adam"]})
        if req.url.path == "/v1/audio/speech":
            return httpx.Response(200, content=_wav_bytes(0.5, 24_000))
        return httpx.Response(404)

    mock_httpx(handler)
    kokoro = SelfHostedKokoroAdapter()
    creds = {"endpoint_url": "http://127.0.0.1:8880", "auth_token": "local-secret"}
    probe = kokoro.validate_connection(creds, probe=True)
    assert probe["status"] == "ready"
    assert probe["voices_count"] == 2

    res = kokoro.synthesize("Local open model speech.", "", tmp_path / "kokoro.wav", voice_id="af_heart", credentials=creds)
    assert res.cost_usd is None
    assert res.cost_basis == "unavailable"
    assert "Apache-2.0" in res.license_note


def test_audio_qa_and_pricing_and_alignment(tmp_path):
    good = tmp_path / "good.wav"
    good.write_bytes(_wav_bytes(2.0, 48_000, amp=6000))
    qa_good = analyze_audio_stem(good, slot_seconds=2.2, transcript="This is a normal narration sentence.")
    assert qa_good["passed"] is True

    silent = tmp_path / "silent.wav"
    silent.write_bytes(_wav_bytes(1.0, 48_000, amp=0))
    qa_silent = analyze_audio_stem(silent, slot_seconds=1.0, transcript="Should not be silent.")
    assert qa_silent["passed"] is False

    wrong_rate = tmp_path / "wrong_rate.wav"
    wrong_rate.write_bytes(_wav_bytes(1.0, 22_050, amp=5000))
    qa_rate = analyze_audio_stem(wrong_rate, expected_rate=48_000)
    assert qa_rate["passed"] is False

    # Missing scene caught at inventory level
    inv = {"narration_enabled": True, "assets": [{"kind": "narration", "scene_id": "s1", "path": "good.wav"}]}
    spec = {"scenes": [
        {"id": "s1", "start_seconds": 0, "end_seconds": 2.2, "narration": "Hello world"},
        {"id": "s2", "start_seconds": 2.2, "end_seconds": 4.0, "narration": "Missing audio"},
    ]}
    inv_qa = validate_narration_inventory(inv, spec, tmp_path)
    assert inv_qa["passed"] is False
    assert any("Missing narration audio segment for scene 's2'" in e for e in inv_qa["errors"])

    # Alignment helper
    words = character_alignment_to_words(list("Hi there"), [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7], [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8])
    assert words == [
        {"word": "Hi", "start_seconds": 0.0, "end_seconds": 0.2, "source": "provider_alignment"},
        {"word": "there", "start_seconds": 0.3, "end_seconds": 0.8, "source": "provider_alignment"},
    ]

    # Pricing transparency
    est_el = estimate_speech_cost("elevenlabs", "eleven_multilingual_v2", text="Test")
    assert est_el["estimated_usd"] is None and est_el["basis"] == "unavailable"
    obs_dg, basis_dg, _ = observed_speech_cost("deepgram", "aura-2", usage={"characters": 1000})
    assert obs_dg == pytest.approx(0.03) and basis_dg == "observed"


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg is required")
def test_multi_speaker_broker_and_targeted_scene_preservation(tmp_path):
    class StubAdapter:
        def __init__(self, pid: str):
            self.pid = pid
            self.calls: list[tuple[str, str]] = []

        def synthesize(self, text, direction, destination: Path, *, model_id=None, voice_id=None, config=None, credentials=None):
            self.calls.append((voice_id or "", text))
            destination.write_bytes(_wav_bytes(0.45, 24_000, amp=5000))
            from studio.providers.speech_base import SpeechSynthesisResult, interpolated_word_timings

            return SpeechSynthesisResult(
                audio_path=destination,
                duration_seconds=0.45,
                sample_rate=24_000,
                channels=1,
                codec="pcm_s16le",
                provider_id=self.pid,
                model_id=model_id or "m1",
                voice_id=voice_id or "v1",
                origin=f"{self.pid}:m1",
                license_note="Test license",
                transcript=text,
                word_timings=interpolated_word_timings(text, 0.45),
                timing_source="interpolated_fallback",
                usage={"characters": len(text), "audio_seconds": 0.45},
                cost_usd=0.001,
                cost_basis="observed",
            )

    adapters = {"elevenlabs": StubAdapter("elevenlabs"), "deepgram": StubAdapter("deepgram")}
    spec = {
        "style_id": "comics",
        "genre": "mystery",
        "language": "en",
        "audio_plan": {"voice_id": "v_narrator", "music_rights_profile": "original", "pronunciations": {"AVS": "A V S"}},
        "scenes": [
            {
                "id": "s1",
                "start_seconds": 0,
                "end_seconds": 2.5,
                "purpose": "Dialogue",
                "narration": "Host and Guest speak",
                "dialogue": [
                    {"speaker_id": "character_a", "text": "Welcome to AVS!"},
                    {"speaker_id": "character_b", "text": "Glad to be here."},
                ],
            },
            {
                "id": "s2",
                "start_seconds": 2.5,
                "end_seconds": 4.5,
                "purpose": "Outro",
                "narration": "Goodbye from AVS.",
            },
        ],
    }
    cfg = VoiceConfiguration(provider_id="elevenlabs", model_id="eleven_multilingual_v2", voice_id="v_narrator", language="en")
    cast = {
        "character_a": {"speaker_id": "character_a", "provider_id": "elevenlabs", "model_id": "eleven_multilingual_v2", "voice_id": "v_a"},
        "character_b": {"speaker_id": "character_b", "provider_id": "deepgram", "model_id": "aura-2", "voice_id": "aura-2-thalia-en"},
    }
    inv1 = synthesize_narration_stems(
        spec,
        tmp_path,
        voice_config=cfg,
        speaker_cast=cast,
        speech_resolver=lambda pid: (adapters[pid], {}),
    )
    assert len(inv1["assets"]) == 2
    assert adapters["elevenlabs"].calls == [("v_a", "Welcome to A V S!"), ("v_narrator", "Goodbye from A V S.")]
    assert adapters["deepgram"].calls == [("aura-2-thalia-en", "Glad to be here.")]
    s1_sha = inv1["assets"][0]["sha256"]

    # Targeted regeneration of s2 only keeps s1 untouched without calling character_a/character_b
    adapters["elevenlabs"].calls.clear()
    adapters["deepgram"].calls.clear()
    inv2 = synthesize_narration_stems(
        spec,
        tmp_path,
        voice_config=cfg,
        speaker_cast=cast,
        speech_resolver=lambda pid: (adapters[pid], {}),
        targeted_scene_ids={"s2"},
        existing_inventory=inv1,
        attempt=2,
    )
    assert inv2["assets"][0]["sha256"] == s1_sha
    assert adapters["deepgram"].calls == []
    assert adapters["elevenlabs"].calls == [("v_narrator", "Goodbye from A V S.")]


def test_connection_and_create_video_contract_validation():
    conn = ConnectionInput(provider_id="azure_speech", credentials={"api_key": "k", "region": "eastus"})
    assert conn.provider_id == "azure_speech"
    with pytest.raises(ValueError):
        ConnectionInput(provider_id="azure_speech", credentials={"api_key": "k"})
    vid = CreateVideo(
        topic="Test",
        voice_config=VoiceConfiguration(provider_id="elevenlabs", model_id="eleven_multilingual_v2", voice_id="v1", language="en"),
    )
    assert vid.voice_config is not None
