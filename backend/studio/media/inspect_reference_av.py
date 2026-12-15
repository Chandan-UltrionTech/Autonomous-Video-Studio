"""Isolated FFmpeg decoder for bounded project reference clips."""

import json
import math
import subprocess
import sys
from array import array
from fractions import Fraction
from pathlib import Path

MAX_SECONDS = 30
SAMPLE_FPS = 4
FRAME_BYTES = 64 * 36 * 3


def audio_observations(path):
    raw = ffmpeg(
        path, "-map", "0:a:0", "-t", str(MAX_SECONDS), "-ac", "1", "-ar", "8000",
        "-f", "s16le", "pipe:1",
    ).stdout
    samples = array("h")
    samples.frombytes(raw)
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        return None

    def dbfs(value):
        return round(max(-96.0, 20 * math.log10(max(1e-6, value / 32768))), 2)

    windows = [samples[index : index + 2000] for index in range(0, len(samples), 2000)]
    levels = [dbfs(math.sqrt(sum(value * value for value in window) / len(window))) for window in windows]
    peak = dbfs(max(abs(value) for value in samples))
    rms = dbfs(math.sqrt(sum(value * value for value in samples) / len(samples)))
    quiet_fraction = round(sum(value < -45 for value in levels) / len(levels), 3)
    active_fraction = round(1.0 - quiet_fraction, 3)
    crossings = sum(
        1 for left, right in zip(samples, samples[1:])
        if (left >= 0 > right) or (left < 0 <= right)
    )
    zcr = round(crossings / max(1, len(samples) - 1), 4)
    pause_groups = 0
    in_quiet = False
    quiet_run = 0
    for lvl in levels:
        if lvl < -45:
            quiet_run += 1
            if not in_quiet and quiet_run >= 2:
                in_quiet = True
                pause_groups += 1
        else:
            in_quiet = False
            quiet_run = 0
    rises = [
        index / 4 for index, (previous, current) in enumerate(zip(levels, levels[1:]), 1)
        if current >= -35 and current - previous >= 8
    ][:30]
    if active_fraction <= 0.05:
        cadence_profile = "silent"
    elif pause_groups >= 2 and len(rises) >= 2:
        cadence_profile = "conversational_bursts"
    elif quiet_fraction >= 0.35:
        cadence_profile = "sparse_pauses"
    else:
        cadence_profile = "continuous_bed"
    return {
        "peak_dbfs": peak,
        "rms_dbfs": rms,
        "quiet_fraction": quiet_fraction,
        "level_rise_seconds": rises,
        "dynamic_range_db": round(max(0.0, peak - rms), 2),
        "active_fraction": active_fraction,
        "zero_crossing_rate": zcr,
        "pause_count": pause_groups,
        "cadence_profile": cadence_profile,
    }


def representative_times(duration, changes):
    times = [duration * fraction for fraction in (0.2, 0.5, 0.8)]
    # Use the strongest observed visual changes as additional samples while retaining full-clip coverage.
    candidates = sorted(enumerate(changes, 1), key=lambda pair: -pair[1])
    for index, score in candidates:
        if score < 0.24 or len(times) == 6:
            break
        timestamp = index / SAMPLE_FPS
        if 0 < timestamp < duration * 0.95 and all(abs(timestamp - existing) >= 0.18 for existing in times):
            times.append(timestamp)
    return [round(value, 4) for value in sorted(times)]


def edit_observations(duration, changes):
    candidates = [index for index, value in enumerate(changes, 1) if value >= 0.24 and index / SAMPLE_FPS < duration]
    groups = []
    for index in candidates:
        if groups and index == groups[-1][-1] + 1:
            groups[-1].append(index)
        else:
            groups.append([index])
    boundaries = [max(group, key=lambda index: changes[index - 1]) for group in groups[:30]]
    cut_seconds = [index / SAMPLE_FPS for index in boundaries]
    marks = [0.0, *cut_seconds, duration]
    intervals = [round(end - start, 4) for start, end in zip(marks, marks[1:])]
    motion = [value for value in changes if value < 0.24]
    cuts_per_min = round(len(cut_seconds) / (duration / 60.0), 2) if duration > 0 else 0.0
    sorted_iv = sorted(intervals)
    median_shot = sorted_iv[len(sorted_iv) // 2] if sorted_iv else round(duration, 4)
    if cuts_per_min == 0:
        rhythm = "static"
    elif cuts_per_min < 12:
        rhythm = "deliberate"
    elif cuts_per_min < 30:
        rhythm = "balanced"
    else:
        rhythm = "rapid"
    return {
        "sampling_fps": SAMPLE_FPS,
        "estimated_cut_seconds": cut_seconds,
        "interval_lengths_seconds": intervals,
        "mean_between_cut_pixel_change": round(sum(motion) / len(motion), 4) if motion else None,
        "cuts_per_minute": cuts_per_min,
        "median_shot_seconds": round(float(median_shot), 4),
        "rhythm_profile": rhythm,
    }


def motion_observations(frames, changes):
    non_cut = [(idx, score) for idx, score in enumerate(changes, 1) if score < 0.24]
    values = [score for _, score in non_cut]
    mean_m = round(sum(values) / len(values), 4) if values else 0.0
    peak_m = round(max(values), 4) if values else 0.0
    if mean_m < 0.01:
        cadence = "minimal"
    elif mean_m < 0.04:
        cadence = "gentle"
    elif mean_m < 0.10:
        cadence = "moderate"
    else:
        cadence = "dynamic"

    center_sum = 0.0
    edge_sum = 0.0
    center_n = 0
    edge_n = 0
    for idx, _ in non_cut[:40]:
        left, right = frames[idx - 1], frames[idx]
        for y in range(36):
            for x in range(64):
                off = (y * 64 + x) * 3
                diff = (abs(left[off] - right[off]) + abs(left[off + 1] - right[off + 1]) + abs(left[off + 2] - right[off + 2])) / (3 * 255)
                if 16 <= x < 48 and 9 <= y < 27:
                    center_sum += diff
                    center_n += 1
                else:
                    edge_sum += diff
                    edge_n += 1
    center_avg = center_sum / max(1, center_n)
    edge_avg = edge_sum / max(1, edge_n)
    if peak_m < 0.01:
        zone = "minimal"
    elif center_avg > edge_avg * 1.25:
        zone = "center"
    elif edge_avg > center_avg * 1.25:
        zone = "edges"
    else:
        zone = "uniform"

    high_secs = [round(idx / SAMPLE_FPS, 4) for idx, score in non_cut if score >= max(0.05, mean_m * 1.5)][:20]
    return {
        "mean_motion": mean_m,
        "peak_motion": peak_m,
        "motion_cadence": cadence,
        "primary_motion_zone": zone,
        "high_motion_seconds": high_secs,
    }


def probe(path):
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-probesize",
            "5000000",
            "-show_entries",
            "format=format_name,duration:stream=codec_type,codec_name,width,height,avg_frame_rate",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=8,
    )
    data = json.loads(result.stdout)
    duration = float(data["format"]["duration"])
    if not math.isfinite(duration) or not 0 < duration <= MAX_SECONDS:
        raise ValueError("Reference duration is outside the supported range.")
    return data, duration


def ffmpeg(source, *options):
    return subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-threads",
            "2",
            "-filter_threads",
            "1",
            "-protocol_whitelist",
            "file",
            "-i",
            str(source),
            *options,
        ],
        check=True,
        capture_output=True,
        timeout=28,
    )


def video_facts(source, output, streams, duration):
    (video,) = [stream for stream in streams if stream["codec_type"] == "video"]
    audio = [stream for stream in streams if stream["codec_type"] == "audio"]
    width, height = int(video["width"]), int(video["height"])
    fps = float(Fraction(video["avg_frame_rate"]))
    if not (
        video["codec_name"] == "h264"
        and 2 <= width <= 1920
        and 2 <= height <= 1920
        and width * height <= 2_073_600
        and 0 < fps <= 60
        and len(audio) <= 1
        and all(stream["codec_name"] == "aac" for stream in audio)
    ):
        raise ValueError("Unsupported video profile.")
    ffmpeg(
        source,
        "-map",
        "0:v:0",
        "-map",
        "0:a:0?",
        "-map_metadata",
        "-1",
        "-map_chapters",
        "-1",
        "-vf",
        "scale=trunc(iw/2)*2:trunc(ih/2)*2,fps=30,setsar=1",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "23",
        "-pix_fmt",
        "yuv420p",
        "-threads",
        "2",
        "-c:a",
        "aac",
        "-ac",
        "1",
        "-b:a",
        "96k",
        "-t",
        str(MAX_SECONDS),
        "-movflags",
        "+faststart",
        str(output),
    )
    raw = ffmpeg(
        output,
        "-map",
        "0:v:0",
        "-vf",
        "fps=4,scale=64:36",
        "-frames:v",
        str(MAX_SECONDS * SAMPLE_FPS),
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "pipe:1",
    ).stdout
    frames = [raw[i : i + FRAME_BYTES] for i in range(0, len(raw), FRAME_BYTES)]
    changes = [
        sum(abs(a - b) for a, b in zip(left, right, strict=True)) / (FRAME_BYTES * 255)
        for left, right in zip(frames, frames[1:])
    ]
    return {
        "original_format": "MP4",
        "width": width,
        "height": height,
        "fps": round(fps, 4),
        "duration_seconds": round(duration, 4),
        "has_audio": bool(audio),
        "audio_observations": audio_observations(output) if audio else None,
        "visual_change_seconds": [index / SAMPLE_FPS for index, score in enumerate(changes, 1) if score >= 0.24][:30],
        "mean_pixel_change": round(sum(changes) / len(changes), 4) if changes else None,
        "representative_seconds": representative_times(duration, changes),
        "edit_observations": edit_observations(duration, changes),
        "motion_observations": motion_observations(frames, changes),
    }


def normalize(kind, source, output, facts):
    data, duration = probe(source)
    format_name = data["format"]["format_name"].split(",")
    streams = data["streams"]
    if kind == "video" and "mp4" in format_name:
        details = video_facts(source, output, streams, duration)
    elif (
        kind == "audio"
        and set(format_name) & {"wav", "mp3"}
        and (len(streams) == 1 and streams[0]["codec_type"] == "audio")
    ):
        ffmpeg(
            source,
            "-map",
            "0:a:0",
            "-map_metadata",
            "-1",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-t",
            str(MAX_SECONDS),
            "-c:a",
            "pcm_s16le",
            str(output),
        )
        details = {
            "original_format": format_name[0].upper(),
            "duration_seconds": round(duration, 4),
            "sample_rate": 24000,
            "channels": 1,
            "audio_observations": audio_observations(output),
        }
    else:
        raise ValueError("Unsupported reference format.")
    facts.write_text(json.dumps(details, allow_nan=False), encoding="utf-8")


def contact_sheet(source, output, samples):
    from PIL import Image, ImageDraw

    data, duration = probe(source)
    if "mp4" not in data["format"]["format_name"].split(","):
        raise ValueError("Expected normalized MP4.")
    times = [float(value) for value in samples]
    if not 3 <= len(times) <= 6 or any(not math.isfinite(value) or not 0 <= value < duration for value in times):
        raise ValueError("Invalid frame timestamps.")
    sheet = Image.new("RGB", (960, 204 * math.ceil(len(times) / 3)), "#20242a")
    labels = ImageDraw.Draw(sheet)
    for index, position in enumerate(times):
        pixels = ffmpeg(
            source, "-ss", str(position), "-map", "0:v:0", "-frames:v", "1",
            "-vf", "scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2",
            "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
        ).stdout
        frame = Image.frombytes("RGB", (320, 180), pixels)
        row, column = divmod(index, 3)
        x, y = column * 320, row * 204
        sheet.paste(frame, (x, y))
        labels.text((x + 8, y + 184), f"{position:.3f} s", fill="white")
    sheet.save(output, format="PNG")


if __name__ == "__main__":
    if sys.argv[1] == "contact_sheet":
        contact_sheet(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4:])
    else:
        normalize(sys.argv[1], *(Path(value) for value in sys.argv[2:]))
