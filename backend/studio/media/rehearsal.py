"""Temporary local speech rehearsal with sample-clock captions and no provider fallback."""
import base64
import io
import subprocess
import wave
from array import array
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from ..contracts import Error, LocalRehearsalInput
from .audio import SAMPLE_RATE, run_local, speak, speech_engine
from .audio_qa import analyze_audio_stem
from .voice_audition import AUDITION_LOCK

REHEARSAL_LOCK = Lock()


def _stamp(seconds):
    minutes, ms = divmod(round(seconds * 1000), 60000)
    seconds, ms = divmod(ms, 1000)
    return f"00:{minutes:02d}:{seconds:02d},{ms:03d}"


def rehearse(body: LocalRehearsalInput):
    engine = speech_engine()
    if not engine:
        raise Error("AUDITION_UNAVAILABLE", "Install an English system voice to rehearse locally.", 503)
    if not REHEARSAL_LOCK.acquire(blocking=False):
        raise Error("AUDITION_BUSY", "A system voice is in use. Try again shortly.", 429)
    try:
        # The Create page enumerates installed voices at mount. Let the first
        # rehearsal wait for that read while rejecting concurrent submissions.
        if not AUDITION_LOCK.acquire(timeout=15):
            raise Error("AUDITION_BUSY", "The voice check is still running. Try again shortly.", 429)
        try:
            with TemporaryDirectory(prefix="avs-rehearsal-") as directory:
                return _render(Path(directory), engine, body.text.splitlines())
        finally:
            AUDITION_LOCK.release()
    except (OSError, EOFError, ValueError, subprocess.TimeoutExpired, wave.Error):
        raise Error("AUDITION_UNAVAILABLE", "Local English speech or FFmpeg is unavailable.", 503) from None
    finally:
        REHEARSAL_LOCK.release()


def _render(work, engine, lines):
    audio = io.BytesIO()
    cues, subtitles, warnings = [], [], []
    with wave.open(audio, "wb") as output:
        output.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        for number, line in enumerate(lines, 1):
            source, normalized = work / f"{number}.wav", work / f"mono-{number}.wav"
            voice = speak(line, work, source, "en", "system", engine)
            result = run_local(["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file",
                                "-i", str(source), "-ar", str(SAMPLE_RATE), "-ac", "1", "-t", "31",
                                "-c:a", "pcm_s16le", str(normalized)], timeout=20)
            if result.returncode:
                raise ValueError("Audio conversion failed")
            report = analyze_audio_stem(normalized, transcript=line)
            span = report["metrics"].get("speech_span")
            if not report["passed"] or not span:
                raise Error("AUDITION_INVALID", f"No usable speech for line {number}. Try different wording.", 422)
            with wave.open(str(normalized), "rb") as speech:
                # Keep a natural pause between lines. Trim only the near-zero
                # tail, never a quiet ending based on the louder cue threshold.
                samples = array("h", speech.readframes(speech.getnframes()))
                tail = next((i for i, x in enumerate(reversed(samples)) if abs(x) > 8), 0)
                frames = len(samples) - max(0, tail - round(0.35 * SAMPLE_RATE))
                if speech.getnframes() >= 31 * SAMPLE_RATE or output.tell() + frames > 30 * SAMPLE_RATE:
                    raise Error("AUDITION_TOO_LONG", "Shorten this rehearsal to 30 seconds.", 422)
                offset = output.tell() / SAMPLE_RATE
                output.writeframes(samples[:frames].tobytes())
            start, end = (round(offset + span[k], 3) for k in ("start_seconds", "end_seconds"))
            cues.append({"text": line, "start_seconds": start, "end_seconds": end,
                         "words_per_second": report["metrics"]["words_per_second"]})
            subtitles.append(f"{number}\n{_stamp(start)} --> {_stamp(end)}\n{line}\n")
            warnings.extend(f"Line {number} — {warning}" for warning in report["warnings"])
        duration = output.tell() / SAMPLE_RATE
    return {"voice": voice, "duration_seconds": round(duration, 3), "cues": cues, "warnings": warnings,
            "wav_base64": base64.b64encode(audio.getvalue()).decode("ascii"), "srt": "\n".join(subtitles)}
