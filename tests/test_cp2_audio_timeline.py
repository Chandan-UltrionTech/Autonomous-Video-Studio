"""W09 audio: timeline contract (rights, speakers, bounds), stem invalidation, and measured onset/tempo/speech DSP on
real PCM. Measurements are technical evidence, not judgments of performance quality."""
import math
import struct
import wave

import pytest
from studio.contracts import Error
from studio.media import audio_timeline as at

SHA = "a" * 64


def _write(path, samples, rate=48000):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", max(-32767, min(32767, int(s)))) for s in samples))
    return path


def clicks(bpm=120, seconds=6, rate=48000):
    period = int(rate * 60 / bpm)
    out = [0.0] * (rate * seconds)
    for start in range(rate // 4, len(out), period):
        for i in range(600):
            if start + i < len(out):
                out[start + i] = 20000 * math.exp(-i / 90) * math.sin(2 * math.pi * 1800 * i / rate)
    return out


def test_measured_tempo_onsets_and_beat_alignment(tmp_path):
    path = _write(tmp_path / "m.wav", clicks())
    found = at.onsets(path)["onsets_seconds"]
    assert len(found) >= 10 and abs(found[0] - 0.25) < 0.03
    assert all(abs((b - a) - 0.5) < 0.03 for a, b in zip(found, found[1:]))
    assert abs(at.tempo(path)["bpm"] - 120) <= 2
    report = at.align_to_beats([1.26, 1.5], found)
    assert report[0]["aligned"] and not report[1]["aligned"]


def test_speech_span_and_silence(tmp_path):
    rate = 48000
    tone = [0.0] * rate + [9000 * math.sin(2 * math.pi * 220 * i / rate) for i in range(rate * 2)] + [0.0] * rate
    span = at.speech_span(_write(tmp_path / "s.wav", tone))
    assert span["voiced"] and abs(span["start_seconds"] - 1.0) < 0.02 and abs(span["end_seconds"] - 3.0) < 0.02
    assert not at.speech_span(_write(tmp_path / "q.wav", [0.0] * rate))["voiced"]


def _cue(**over):
    return {"id": "n1", "role": "speech", "scene_id": "s1", "start_sample": 0, "end_sample": 48000,
            "asset_sha256": SHA, "rights": "provider_tos", "speaker": "narrator"} | over


def test_timeline_contract_and_stem_invalidation():
    timeline = at.parse_timeline({"total_samples": 480000, "cues": [
        _cue(), _cue(id="m1", role="music", start_sample=0, end_sample=480000, speaker=None, rights="licensed:cc-by"),
        {"id": "hold", "role": "silence", "scene_id": "s2", "start_sample": 240000, "end_sample": 288000}]})
    before = timeline.stem_fingerprints()
    edited = timeline.model_copy(update={"cues": [timeline.cues[0].model_copy(update={"gain_db": -3}), *timeline.cues[1:]]})
    changed = {k for k, v in edited.stem_fingerprints().items() if before[k] != v}
    assert changed == {"s1:speech"}  # only the edited stem is invalidated
    for bad in ({"cues": [_cue(rights=None)]}, {"cues": [_cue(speaker=None)]}, {"cues": [_cue(end_sample=10**9)]},
                {"cues": [_cue(), _cue(id="n2", start_sample=24000, end_sample=72000)]},
                {"cues": [_cue(start_sample=10, end_sample=5)]}):
        with pytest.raises(Error):
            at.parse_timeline({"total_samples": 480000} | bad)
