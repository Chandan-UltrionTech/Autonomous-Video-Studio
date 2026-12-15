import wave
from io import BytesIO

import pytest
from studio.contracts import Error
from studio.media import voice_audition as auditions


def test_local_audition_uses_the_production_voice_and_caches_fixed_sample(monkeypatch):
    monkeypatch.setattr(auditions, "speech_engine", lambda: "fixture-engine")
    calls = []

    def speak(text, directory, destination, language, voice, engine):
        calls.append((text, language, voice, engine))
        with wave.open(str(destination), "wb") as audio:
            audio.setparams((1, 2, 24_000, 0, "NONE", "not compressed"))
            audio.writeframes(b"\x18\x00" * 24_000)

    monkeypatch.setattr(auditions, "speak", speak)
    try:
        first = auditions.voice_audition("system-female", "en")
        assert auditions.voice_audition("system-female", "EN") == first
        with wave.open(BytesIO(first), "rb") as wav:
            assert wav.getnframes() == 24_000
        assert calls == [(auditions.SAMPLE, "en", "system-female", "fixture-engine")]
        with pytest.raises(Error, match="local English voices"):
            auditions.voice_audition("marin", "en")
        with pytest.raises(Error, match="local English voices"):
            auditions.voice_audition("system-female", "fr")
    finally:
        auditions._sample.cache_clear()
