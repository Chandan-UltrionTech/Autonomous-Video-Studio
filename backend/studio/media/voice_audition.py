"""Render reusable auditions with the same local speech engine as production."""

import subprocess
import wave
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from ..contracts import Error
from .audio import LANGUAGE_ALIASES, speak, speech_engine

VOICES = ("system", "system-female", "system-male")
AUDITION_LOCK = Lock()
SAMPLE = "Follow the story as we bring a small idea to life."


def voice_audition(voice: str, language: str) -> bytes:
    language = language.strip().lower()
    language = LANGUAGE_ALIASES.get(language, language)
    if voice not in VOICES or language not in {"en", "en-us", "en-gb"}:
        raise Error("AUDITION_UNSUPPORTED", "Auditions are available for local English voices.", 404)
    engine = speech_engine()
    if engine is None:
        raise Error("AUDITION_UNAVAILABLE", "The local speech engine is unavailable.", 503)
    with AUDITION_LOCK:
        return _sample(engine, language, voice)


def available_voice_auditions() -> tuple[str, ...]:
    engine = speech_engine()
    if engine is None:
        return ()
    with AUDITION_LOCK:
        return _available_english_voices(engine)


@lru_cache(maxsize=2)
def _available_english_voices(engine: str) -> tuple[str, ...]:
    available = []
    for voice in VOICES:
        try:
            _sample(engine, "en", voice)
        except Error:
            continue
        available.append(voice)
    return tuple(available)


@lru_cache(maxsize=9)
def _sample(engine: str, language: str, voice: str) -> bytes:
    try:
        with TemporaryDirectory(prefix="avs-audition-") as directory:
            work = Path(directory)
            path = work / "sample.wav"
            speak(SAMPLE, work, path, language, voice, engine)
            if path.stat().st_size > 2 * 1024**2:
                raise ValueError("Unexpected sample size.")
            with wave.open(str(path), "rb") as wav:
                duration = wav.getnframes() / wav.getframerate()
                if not 0 < duration <= 12 or not wav.readframes(1):
                    raise ValueError("Unexpected sample duration.")
            return path.read_bytes()
    except (EOFError, OSError, ValueError, subprocess.TimeoutExpired, wave.Error):
        raise Error("AUDITION_UNAVAILABLE", "This voice is unavailable in the requested locale.", 503) from None
