from __future__ import annotations

import json
import re
import subprocess
from fractions import Fraction
from pathlib import Path

from .audio import run_local


def _durations(log: str, field: str) -> list[float]:
    values = re.findall(rf"\b{field}:\s*(\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)", log)
    return [float(value) for value in values]


def validate_video(
    video: Path,
    settings: dict,
    duration: float,
    *,
    speech_expected: bool = False,
    technical_warnings: list[str] | None = None,
) -> dict:
    """Inspect only studio-rendered files or files already accepted by an isolated decoder."""
    errors: list[str] = []
    warnings = list(technical_warnings or [])
    qa = {
        "passed": False,
        "errors": errors,
        "warnings": warnings,
        "ffprobe": None,
        "analysis": None,
    }
    if not video.is_file() or video.stat().st_size <= 32:
        errors.append("Video is absent or empty.")
        return qa

    try:
        probe = run_local(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-show_format",
                "-show_streams",
                "-print_format",
                "json",
                str(video),
            ],
            timeout=35,
        )
        if probe.returncode:
            errors.append("FFprobe could not read the MP4.")
            return qa
        report = json.loads(probe.stdout)
        report.get("format", {}).pop("filename", None)
        qa["ffprobe"] = report
        streams = report["streams"]
        v_streams = [s for s in streams if s["codec_type"] == "video"]
        a_streams = [s for s in streams if s["codec_type"] == "audio"]
        if len(v_streams) != 1:
            errors.append("MP4 must contain exactly one video stream.")
            return qa
        v = v_streams[0]
        if (v.get("width"), v.get("height")) != (settings["width"], settings["height"]):
            errors.append("Video dimensions do not match the request.")
        if v.get("codec_name") != settings["codec"] or v.get("pix_fmt") != "yuv420p":
            errors.append(
                "Video codec or pixel format does not match the browser-compatible render profile."
            )
        if abs(float(Fraction(v.get("avg_frame_rate", "0"))) - settings["fps"]) > 0.1:
            errors.append("Average frame rate does not match the request.")
        actual_duration = float(report["format"]["duration"])
        tolerance = max(0.06, 1.1 / settings["fps"])
        if abs(duration - actual_duration) > tolerance:
            errors.append("Video duration does not match the requested timeline.")
        audio_required = settings["narration"] or settings["music"] != "off"
        if audio_required and len(a_streams) != 1:
            errors.append("This render requires exactly one audio stream.")
        elif a_streams:
            if a_streams[0].get("codec_name") != "aac":
                errors.append("Audio stream does not use AAC.")
            if (
                abs(
                    float(a_streams[0].get("duration", actual_duration))
                    - actual_duration
                )
                > tolerance
            ):
                errors.append("Audio duration does not match the video timeline.")
        if errors:
            return qa

        command = [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-v",
            "info",
            "-xerror",
            "-err_detect",
            "explode",
            "-protocol_whitelist",
            "file",
            "-threads",
            "2",
            "-i",
            str(video),
            "-map",
            "0:v:0",
            "-vf",
            "scale=360:-2,blackdetect=d=0.18:pix_th=0.08:pic_th=0.98",
            "-filter_threads",
            "2",
        ]
        if a_streams:
            command.extend(
                ["-map", "0:a:0", "-af", "silencedetect=n=-45dB:d=0.45,volumedetect"]
            )
        command.extend(["-f", "null", "-"])
        decoded = run_local(command, timeout=max(45, round(duration * 3)))
        if decoded.returncode:
            errors.append("FFmpeg reported an error during full-stream decoding.")
            return qa
        log = decoded.stderr.decode("utf-8", errors="replace")
        black = _durations(log, "black_duration")
        silence = _durations(log, "silence_duration")
        peaks = re.findall(r"\bmax_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", log)
        peak = float(peaks[-1]) if peaks else None
        qa["analysis"] = {
            "full_decode": True,
            "black_intervals_seconds": black,
            "silent_intervals_seconds": silence,
            "max_volume_dbfs": peak,
        }
        if black and max(black) > min(0.5, actual_duration * 0.2):
            errors.append("Video contains a prolonged black interval.")
        if speech_expected and (
            peak is None or peak < -35 or sum(silence) > actual_duration * 0.96
        ):
            errors.append("Expected narration is missing or inaudible.")
        elif speech_expected and sum(silence) > actual_duration * 0.55:
            warnings.append("Extended silence detected. Review narration pacing.")
        if peak is not None and peak > -0.2:
            warnings.append("Audio level approaches clipping.")
    except subprocess.TimeoutExpired:
        errors.append("Media QA exceeded its timeout.")
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError):
        errors.append("Media QA could not interpret the file properties.")
    qa["passed"] = not errors
    return qa
