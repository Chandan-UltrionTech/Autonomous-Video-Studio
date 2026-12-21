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


def near_static_intervals(log, duration, quiet):
    """Match FFmpeg events in order, including a hold extending to the last decoded frame."""
    intervals = []
    start = None
    for event, value in re.findall(r"\bfreeze_(start|end):\s*([0-9]+(?:\.[0-9]+)?)", log) + [("end", duration)]:
        time = min(duration, float(value))
        if event == "start":
            start = time
        elif start is not None:
            if time > start:
                item = {"start_seconds": round(start, 4), "end_seconds": round(time, 4)}
                if quiet is not None:
                    overlap = sum(max(0, min(time, q["end_seconds"]) - max(start, q["start_seconds"])) for q in quiet)
                    item["quiet_overlap_seconds"] = round(overlap, 4)
                intervals.append(item)
            start = None
    return intervals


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
            "scale=360:-2,blackdetect=d=0.18:pix_th=0.08:pic_th=0.98,freezedetect=n=-50dB:d=0.75",
            "-filter_threads",
            "2",
        ]
        if a_streams:
            command.extend(
                ["-map", "0:a:0", "-af", "ebur128=peak=true:framelog=verbose,silencedetect=n=-45dB:d=0.45,volumedetect"]
            )
        command.extend(["-f", "null", "-"])
        decoded = run_local(command, timeout=max(45, round(duration * 3)))
        if decoded.returncode:
            errors.append("FFmpeg reported an error during full-stream decoding.")
            return qa
        log = decoded.stderr.decode("utf-8", errors="replace")
        black = _durations(log, "black_duration")
        black_segments = [
            {"start": float(start), "end": float(end)}
            for start, end in re.findall(r"\bblack_start:(\d+(?:\.\d+)?)\s+black_end:(\d+(?:\.\d+)?)", log)
        ]
        silence = _durations(log, "silence_duration")
        quiet_intervals = []
        decimal = r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?"
        for end, span in re.findall(rf"\bsilence_end:\s*({decimal})\s*\|\s*silence_duration:\s*({decimal})", log):
            stop = min(actual_duration, float(end))
            start = max(0.0, float(end) - float(span))
            if start < stop:
                quiet_intervals.append({"start_seconds": round(start, 4), "end_seconds": round(stop, 4)})
        peaks = re.findall(r"\bmax_volume:\s*(-?\d+(?:\.\d+)?)\s*dB", log)
        peak = float(peaks[-1]) if peaks else None
        loudness = re.search(r"Integrated loudness:\s*I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", log)
        true_peak_match = re.search(r"True peak:\s*Peak:\s*(-?\d+(?:\.\d+)?)\s*dBFS", log)
        true_peak = float(true_peak_match[1]) if true_peak_match else None
        qa["analysis"] = {
            "full_decode": True,
            "black_intervals_seconds": black,
            "black_segments": black_segments,
            "silent_intervals_seconds": silence,
            "quiet_intervals": quiet_intervals,
            "near_static_intervals": near_static_intervals(log, actual_duration, quiet_intervals if a_streams else None),
            "max_volume_dbfs": peak,
            "integrated_loudness_lufs": float(loudness[1]) if loudness else None,
            "true_peak_dbtp": true_peak,
        }
        if black and max(black) > min(0.5, actual_duration * 0.2):
            errors.append("Video contains a prolonged black interval.")
        if speech_expected and (
            peak is None or peak < -35 or sum(silence) > actual_duration * 0.96
        ):
            errors.append("Expected narration is missing or inaudible.")
        elif speech_expected and sum(silence) > actual_duration * 0.55:
            warnings.append("Extended silence detected. Review narration pacing.")
        if any(level is not None and level > -0.2 for level in (peak, true_peak)):
            warnings.append("Audio level approaches clipping.")
    except subprocess.TimeoutExpired:
        errors.append("Media QA exceeded its timeout.")
    except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError):
        errors.append("Media QA could not interpret the file properties.")
    qa["passed"] = not errors
    return qa


def check_mp4_faststart(video: Path) -> bool | None:
    """Return True if moov atom precedes mdat, False if mdat precedes moov, None if unreadable."""
    try:
        size = video.stat().st_size
        offset = 0
        moov_pos = None
        mdat_pos = None
        with video.open("rb") as fh:
            while offset + 8 <= size:
                fh.seek(offset)
                header = fh.read(8)
                if len(header) < 8:
                    break
                box_size = int.from_bytes(header[:4], "big")
                box_type = header[4:8].decode("latin1", errors="replace")
                if box_size == 1:
                    ext = fh.read(8)
                    if len(ext) < 8:
                        break
                    box_size = int.from_bytes(ext, "big")
                elif box_size == 0:
                    box_size = size - offset
                if box_size < 8:
                    break
                if box_type == "moov" and moov_pos is None:
                    moov_pos = offset
                elif box_type == "mdat" and mdat_pos is None:
                    mdat_pos = offset
                if moov_pos is not None and mdat_pos is not None:
                    return moov_pos < mdat_pos
                offset += box_size
        if moov_pos is not None and mdat_pos is None:
            return True
    except OSError:
        return None
    return None


def validate_variant_against_profile(
    video: Path,
    profile: dict,
    *,
    metadata: dict | None = None,
    base_qa: dict | None = None,
    speech_expected: bool = False,
) -> dict:
    """Validate a concrete MP4 delivery variant against a frozen PlatformProfile snapshot."""
    constraints = profile.get("accepted_constraints") or {}
    recommended = profile.get("recommended_output") or {}
    acct_req = profile.get("account_requirements") or {}
    errors: list[str] = []
    warnings: list[str] = []

    if not video.is_file() or video.stat().st_size <= 32:
        return {"passed": False, "publish_eligible": False, "errors": ["Variant MP4 is missing or empty."], "warnings": [], "ffprobe": None}

    file_size = video.stat().st_size
    if base_qa and base_qa.get("ffprobe"):
        report = base_qa["ffprobe"]
        analysis = base_qa.get("analysis")
    else:
        probe = run_local(
            ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_format", "-show_streams", "-print_format", "json", str(video)],
            timeout=35,
        )
        if probe.returncode:
            return {"passed": False, "publish_eligible": False, "errors": ["FFprobe failed on variant MP4."], "warnings": [], "ffprobe": None}
        report = json.loads(probe.stdout)
        report.get("format", {}).pop("filename", None)
        analysis = None

    streams = report.get("streams") or []
    v_streams = [s for s in streams if s.get("codec_type") == "video"]
    a_streams = [s for s in streams if s.get("codec_type") == "audio"]
    if len(v_streams) != 1:
        errors.append("Variant MP4 must contain exactly one video stream.")
        return {"passed": False, "publish_eligible": False, "errors": errors, "warnings": warnings, "ffprobe": report, "analysis": analysis}

    v = v_streams[0]
    w = int(v.get("width") or 0)
    h = int(v.get("height") or 0)
    codec = str(v.get("codec_name") or "").lower()
    pix_fmt = str(v.get("pix_fmt") or "").lower()
    fps = float(Fraction(v.get("avg_frame_rate", "0") or "0"))
    duration = float((report.get("format") or {}).get("duration") or 0.0)
    bit_rate = float((report.get("format") or {}).get("bit_rate") or 0.0)

    if analysis is None:
        # Perform full decode check so every rendered variant is decode-verified
        dec_qa = validate_video(
            video,
            {
                "width": w,
                "height": h,
                "fps": max(1, round(fps)),
                "codec": codec or "h264",
                "narration": bool(a_streams and speech_expected),
                "music": "auto" if a_streams else "off",
            },
            duration,
            speech_expected=speech_expected,
        )
        analysis = dec_qa.get("analysis")
        if dec_qa.get("errors"):
            errors.extend(e for e in dec_qa["errors"] if e not in errors)
        if dec_qa.get("warnings"):
            warnings.extend(w_msg for w_msg in dec_qa["warnings"] if w_msg not in warnings)

    if constraints.get("codecs") and codec not in constraints["codecs"]:
        errors.append(f"Video codec '{codec}' is not accepted by {profile.get('platform')}/{profile.get('surface')}.")
    if constraints.get("pixel_formats") and pix_fmt not in constraints["pixel_formats"]:
        errors.append(f"Pixel format '{pix_fmt}' is not accepted (requires {constraints['pixel_formats']}).")
    if constraints.get("width_min") and w < int(constraints["width_min"]):
        errors.append(f"Width {w}px is below minimum {constraints['width_min']}px.")
    if constraints.get("width_max") and w > int(constraints["width_max"]):
        errors.append(f"Width {w}px exceeds maximum {constraints['width_max']}px.")
    if constraints.get("height_min") and h < int(constraints["height_min"]):
        errors.append(f"Height {h}px is below minimum {constraints['height_min']}px.")
    if constraints.get("height_max") and h > int(constraints["height_max"]):
        errors.append(f"Height {h}px exceeds maximum {constraints['height_max']}px.")
    if constraints.get("requires_square_or_vertical") and w > h:
        errors.append(f"{profile.get('platform')}/{profile.get('surface')} requires square or vertical dimensions (got {w}x{h}).")
    if constraints.get("requires_landscape") and w <= h:
        errors.append(f"{profile.get('platform')}/{profile.get('surface')} requires landscape dimensions (got {w}x{h}).")
    ratio = w / max(1, h)
    if constraints.get("aspect_ratio_min") and ratio < float(constraints["aspect_ratio_min"]):
        errors.append(f"Aspect ratio {ratio:.2f} is narrower than minimum {constraints['aspect_ratio_min']}.")
    if constraints.get("aspect_ratio_max") and ratio > float(constraints["aspect_ratio_max"]):
        errors.append(f"Aspect ratio {ratio:.2f} is wider than maximum {constraints['aspect_ratio_max']}.")
    if constraints.get("fps_min") and fps < float(constraints["fps_min"]) - 0.1:
        errors.append(f"Frame rate {fps:.2f} fps is below minimum {constraints['fps_min']} fps.")
    if constraints.get("fps_max") and fps > float(constraints["fps_max"]) + 0.1:
        errors.append(f"Frame rate {fps:.2f} fps exceeds maximum {constraints['fps_max']} fps.")
    if constraints.get("duration_min_seconds") and duration < float(constraints["duration_min_seconds"]) - 0.05:
        errors.append(f"Duration {duration:.2f}s is below minimum {constraints['duration_min_seconds']}s.")
    if constraints.get("duration_max_seconds") and duration > float(constraints["duration_max_seconds"]) + 0.05:
        errors.append(f"Duration {duration:.2f}s exceeds maximum {constraints['duration_max_seconds']}s.")
    if constraints.get("max_file_bytes") and file_size > int(constraints["max_file_bytes"]):
        errors.append(f"File size {file_size} bytes exceeds platform limit {constraints['max_file_bytes']} bytes.")
    if constraints.get("video_bitrate_max_mbps") and bit_rate > float(constraints["video_bitrate_max_mbps"]) * 1_000_000:
        errors.append("Video bitrate exceeds platform maximum VBR limit.")

    faststart = check_mp4_faststart(video)
    if constraints.get("require_faststart") and faststart is False:
        errors.append("MP4 moov atom is not front-loaded (faststart required).")

    if a_streams:
        a = a_streams[0]
        a_codec = str(a.get("codec_name") or "").lower()
        sr = int(a.get("sample_rate") or 0)
        ch = int(a.get("channels") or 0)
        if constraints.get("audio_codecs") and a_codec not in constraints["audio_codecs"]:
            errors.append(f"Audio codec '{a_codec}' is not supported.")
        if constraints.get("audio_sample_rate_max") and sr > int(constraints["audio_sample_rate_max"]):
            errors.append(f"Audio sample rate {sr} Hz exceeds maximum {constraints['audio_sample_rate_max']} Hz.")
        if constraints.get("audio_channels") and ch not in constraints["audio_channels"]:
            errors.append(f"Audio channel count {ch} is not supported.")

    # Metadata / privacy checks
    if metadata:
        privacy = metadata.get("privacy")
        allowed_priv = acct_req.get("privacy_options")
        if privacy and allowed_priv and privacy not in allowed_priv:
            errors.append(f"{profile.get('platform')} {profile.get('surface')} does not support '{privacy}' visibility (allowed: {', '.join(allowed_priv)}).")

    # Recommended-quality warnings (non-blocking)
    rec_w, rec_h = recommended.get("width"), recommended.get("height")
    if rec_w and rec_h and (w, h) != (int(rec_w), int(rec_h)):
        warnings.append(f"Rendered at {w}x{h}; platform recommended output is {rec_w}x{rec_h}.")
    rec_fps = recommended.get("fps")
    if rec_fps and abs(fps - float(rec_fps)) > 0.5:
        warnings.append(f"Rendered at {fps:.1f} fps; platform recommends {rec_fps} fps.")
    if not a_streams:
        warnings.append("Variant has no audio track.")
    if (profile.get("safe_zone_rules") or {}).get("guidance"):
        warnings.append(f"Safe zone: {profile['safe_zone_rules']['guidance']}")

    passed = not errors
    publish_eligible = passed and bool(acct_req.get("publish_adapter_available"))
    return {
        "passed": passed,
        "publish_eligible": publish_eligible,
        "faststart": faststart,
        "errors": errors,
        "warnings": warnings,
        "ffprobe": report,
        "analysis": analysis,
        "measured": {
            "width": w,
            "height": h,
            "fps": round(fps, 3),
            "codec": codec,
            "pix_fmt": pix_fmt,
            "duration_ms": round(duration * 1000),
            "file_size": file_size,
            "bitrate_bps": round(bit_rate),
            "audio_channels": int(a_streams[0].get("channels") or 0) if a_streams else 0,
            "audio_sample_rate": int(a_streams[0].get("sample_rate") or 0) if a_streams else 0,
            "audio_codec": str(a_streams[0].get("codec_name") or "") if a_streams else None,
        },
    }
