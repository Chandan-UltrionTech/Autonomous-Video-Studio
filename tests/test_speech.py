import base64
import hashlib
import json
import shutil
import wave
from unittest.mock import MagicMock

import pytest
from studio.media.tts_broker import synthesize_narration_stems
from studio.providers import speech


@pytest.fixture
def realtime_socket(monkeypatch):
    transport = MagicMock()
    socket = transport.return_value.__enter__.return_value
    monkeypatch.setattr(speech, "connect", transport)
    return transport, socket


def response_events(status="completed", pcm=b"\x01\x10" * 24_000):
    yield {"type": "session.created"}
    for chunk in (pcm[:4096], pcm[4096:]):
        yield {
            "type": "response.output_audio.delta",
            "response_id": "response",
            "item_id": "clip",
            "content_index": 0,
            "delta": base64.b64encode(chunk).decode(),
        }
    yield {"type": "response.done", "response": {"id": "response", "status": status}}


def test_realtime_adapter_collects_pcm_and_disables_tools(tmp_path, realtime_socket):
    transport, socket = realtime_socket
    socket.recv.side_effect = map(json.dumps, response_events())
    path = tmp_path / "scene.wav"
    speech.OpenAIRealtimeSpeech("fixture-key", "marin").synthesize("Scene script.", "Warm delivery.", path)
    request = json.loads(socket.send.call_args.args[0])
    assert request["response"]["conversation"] == "none"
    assert request["response"]["tools"] == []
    assert request["response"]["tool_choice"] == "none"
    assert request["response"]["input"][0]["content"] == [{"type": "input_text", "text": "Scene script."}]
    assert transport.call_args.args[0].endswith("?model=gpt-realtime-2.1-mini")
    assert transport.call_args.kwargs["proxy"] is None
    with wave.open(str(path), "rb") as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()) == (1, 2, 24_000, 24_000)


@pytest.mark.parametrize(
    ("status", "pcm", "expected"),
    [
        ("failed", b"\x00\x00", RuntimeError),
        ("incomplete", b"\x00\x00", RuntimeError),
        ("completed", b"\x01", ValueError),
    ],
)
def test_realtime_discards_incomplete_or_invalid_pcm(tmp_path, realtime_socket, status, pcm, expected):
    _, socket = realtime_socket
    socket.recv.side_effect = map(json.dumps, response_events(status, pcm))
    path = tmp_path / "scene.wav"
    with pytest.raises(expected):
        speech.OpenAIRealtimeSpeech("fixture-key", "marin").synthesize("Scene.", "", path)
    assert not path.exists()


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg is required")
def test_narration_broker_keeps_scene_wav_contract_and_legacy_voice(tmp_path, realtime_socket):
    _, socket = realtime_socket
    socket.recv.side_effect = map(json.dumps, response_events())
    spec = {"scenes": [{"id": "intro", "narration": "Read this.", "start_seconds": 0, "end_seconds": 2}]}
    inventory = synthesize_narration_stems(spec, tmp_path, openai_api_key="fixture-key", requested_voice_id="nova")
    (asset,) = inventory["assets"]
    wav_path = tmp_path / asset["path"]
    assert inventory["schema_version"] == "1.0.0"
    assert asset["scene_id"] == "intro"
    assert asset["origin"] == "openai_realtime:gpt-realtime-2.1-mini"
    assert asset["voice"] == "marin"
    assert asset["sha256"] == hashlib.sha256(wav_path.read_bytes()).hexdigest()
    assert speech.OPENAI_NARRATION_ORIGINS["openai_tts:gpt-4o-mini-tts"] == "gpt-4o-mini-tts"
    with wave.open(str(wav_path), "rb") as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, 48_000)
        assert 0.95 <= wav.getnframes() / 48_000 <= 1.05
