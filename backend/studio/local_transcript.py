"""Offline speech draft for normalized references. Never resolve a remote model."""

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore

from .contracts import Error

_capacity = BoundedSemaphore(1)


def speech_draft(path: Path, digest: str) -> dict:
    model = Path(os.getenv("STUDIO_WHISPER_MODEL", str(Path.home() / ".cache/whisper/medium.en.pt")))
    executable = shutil.which("whisper")
    if not executable or not model.is_file():
        raise Error("RUNTIME_NOT_READY", "Install local Whisper and configure STUDIO_WHISPER_MODEL.", 503)
    if not _capacity.acquire(blocking=False):
        raise Error("REFERENCE_BUSY", "Local speech analysis is busy. Try again shortly.", 429)
    try:
        with TemporaryDirectory() as directory:
            source = Path(directory) / "reference.wav"
            content = path.read_bytes()
            if hashlib.sha256(content).hexdigest() != digest:
                raise Error("REFERENCE_MEDIA_CHANGED", "Audio checksum mismatch.", 409)
            source.write_bytes(content)
            command = [
                executable,
                str(source),
                "--model",
                str(model.resolve()),
                "--output_dir",
                directory,
                "--output_format",
                "json",
                "--fp16",
                "False",
                "--threads",
                "4",
                "--verbose",
                "False",
                "--temperature",
                "0",
                "--beam_size",
                "1",
            ]
            if model.name.endswith(".en.pt"):
                command.extend(["--language", "en"])
            subprocess.run(command, timeout=240, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            result = json.loads(source.with_suffix(".json").read_text(encoding="utf-8"))
            segments = [s for s in result["segments"] if s.get("no_speech_prob", 0) < 0.6]
            text = " ".join(s["text"].strip() for s in segments).strip()
            if not text:
                raise Error("NO_SPEECH", "No clear speech detected.", 422)
            duration = max(0.1, segments[-1]["end"] - segments[0]["start"])
            pauses = sum(b["start"] - a["end"] >= 0.5 for a, b in zip(segments, segments[1:]))
            rate = round(len(text.split()) * 60 / duration)
            return {
                "transcript": text[:1400],
                "words_per_minute": rate,
                "segment_pauses": pauses,
                "model": model.name,
                "asset_sha256": digest,
            }
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        raise Error("RUNTIME_NOT_READY", "Local speech analysis failed. Check Whisper and FFmpeg.", 503) from exc
    finally:
        _capacity.release()
