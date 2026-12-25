"""Trusted FFmpeg/ffprobe long-form program assembler (never executes authored code)."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any
from uuid import uuid4

from ..program_plan import ProgramPlan


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def probe_media(path: Path) -> dict[str, Any]:
    if not path.is_file() or path.stat().st_size <= 32:
        raise ValueError(f"Media file is missing or empty: {path}")
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-print_format",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if proc.returncode != 0:
        raise ValueError(f"ffprobe failed for {path.name}: {proc.stderr.strip()}")
    data = json.loads(proc.stdout)
    data.get("format", {}).pop("filename", None)
    return data


def count_decoded_video_frames(path: Path) -> int:
    """Count exact video frames in the container."""
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-count_packets",
            "-show_entries",
            "stream=nb_read_packets",
            "-of",
            "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if proc.returncode != 0 or not proc.stdout.strip().isdigit():
        raise ValueError(f"Could not determine frame count for {path.name}: {proc.stderr.strip()}")
    return int(proc.stdout.strip())


def generate_fixture_chapter_mp4(
    output_path: Path,
    *,
    width: int,
    height: int,
    fps: int,
    duration_seconds: float,
    color: str = "#1f2937",
    tone_hz: int = 440,
) -> dict[str, Any]:
    """Generate a real local H.264/AAC fixture chapter MP4 with audible sine cue (tests only)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = output_path.with_suffix(".tmp.mp4")
    cmd = [
        "ffmpeg",
        "-y",
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s={width}x{height}:r={fps}:d={duration_seconds:.6f}",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency={tone_hz}:sample_rate=48000:duration={duration_seconds:.6f}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "32",
        "-pix_fmt",
        "yuv420p",
        "-r",
        str(fps),
        "-g",
        str(fps * 2),
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-c:a",
        "aac",
        "-b:a",
        "64k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        str(tmp),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if proc.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"Fixture chapter render failed: {proc.stderr.strip()}")
    os.replace(tmp, output_path)
    return {"path": str(output_path), "sha256": sha256_file(output_path), "bytes": output_path.stat().st_size}


def assemble_program(
    plan: ProgramPlan,
    chapter_media: dict[str, dict[str, Any]],
    output_path: Path,
    *,
    work_dir: Path,
) -> dict[str, Any]:
    """Assemble verified chapter media into one immutable master MP4 using atomic promotion.

    Rejects missing audio, corrupt files, hash mismatches, out-of-order chapters, and duration drift.
    Never pads failed chapters.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. Verify strict chapter completeness and media integrity before assembly
    expected_ids = [c.chapter_id for c in plan.chapters]
    if sorted(chapter_media.keys()) != sorted(expected_ids):
        missing = sorted(set(expected_ids) - set(chapter_media.keys()))
        extra = sorted(set(chapter_media.keys()) - set(expected_ids))
        raise ValueError(f"Chapter media set mismatch. Missing: {missing}. Extra: {extra}.")

    list_lines: list[str] = []
    verified_chapters: list[dict[str, Any]] = []
    for idx, ch in enumerate(plan.chapters, start=1):
        entry = chapter_media[ch.chapter_id]
        if int(entry.get("ordinal", idx)) != ch.ordinal:
            raise ValueError(f"Out-of-order chapter '{ch.chapter_id}': expected ordinal {ch.ordinal}.")
        src = Path(entry["path"])
        if not src.is_file() or src.stat().st_size <= 32:
            raise ValueError(f"Chapter '{ch.chapter_id}' media is missing or empty.")
        actual_sha = sha256_file(src)
        expected_sha = entry.get("sha256")
        if actual_sha != expected_sha:
            raise ValueError(f"Chapter '{ch.chapter_id}' SHA-256 mismatch.")
        report = probe_media(src)
        streams = report.get("streams") or []
        v_streams = [s for s in streams if s.get("codec_type") == "video"]
        a_streams = [s for s in streams if s.get("codec_type") == "audio"]
        if len(v_streams) != 1:
            raise ValueError(f"Chapter '{ch.chapter_id}' must have exactly one video stream.")
        if len(a_streams) != 1:
            raise ValueError(f"Chapter '{ch.chapter_id}' is missing required audio stream.")
        expected_sec = ch.duration_frames / plan.fps
        actual_sec = float(report.get("format", {}).get("duration", 0.0))
        if abs(actual_sec - expected_sec) > max(0.1, 2.0 / plan.fps):
            raise ValueError(
                f"Chapter '{ch.chapter_id}' duration mismatch: expected {expected_sec:.3f}s, got {actual_sec:.3f}s."
            )
        safe_path = str(src.resolve()).replace("\\", "/").replace("'", "'\\''")
        list_lines.append(f"file '{safe_path}'")
        verified_chapters.append(
            {
                "chapter_id": ch.chapter_id,
                "ordinal": ch.ordinal,
                "sha256": actual_sha,
                "duration_seconds": round(actual_sec, 4),
            }
        )

    # 2. Concatenate normalized media using FFmpeg concat demuxer to a temp file
    # Stage temp master beside output_path for atomic no-clobber promotion on the same filesystem.
    attempt = uuid4().hex
    concat_list = work_dir / f"{attempt}.concat.txt"
    tmp_master = output_path.parent / f".{output_path.name}.{attempt}.tmp.mp4"
    concat_list.write_text("\n".join(list_lines) + "\n", encoding="utf-8")

    try:
        cmd = [
            "ffmpeg",
            "-y",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-vf",
            f"scale={plan.width}:{plan.height}:force_original_aspect_ratio=decrease,pad={plan.width}:{plan.height}:(ow-iw)/2:(oh-ih)/2,fps={plan.fps},format=yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "30",
            "-colorspace",
            "bt709",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-c:a",
            "aac",
            "-b:a",
            "96k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            str(tmp_master),
        ]
        # Fast stream-copy path when all chapters already match exact target geometry & codecs
        copy_cmd = [
            "ffmpeg",
            "-y",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_list),
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(tmp_master),
        ]
        can_copy = all(c.transition_overlap_ms == 0 for c in plan.chapters) and all(
            (s.get("width"), s.get("height")) == (plan.width, plan.height)
            and s.get("codec_name") == "h264"
            and s.get("pix_fmt") == "yuv420p"
            for entry in chapter_media.values()
            for s in (probe_media(Path(entry["path"])).get("streams") or [])
            if s.get("codec_type") == "video"
        )
        proc = subprocess.run(copy_cmd if can_copy else cmd, capture_output=True, text=True, timeout=300)
        if proc.returncode != 0:
            raise RuntimeError(f"Program assembly failed: {proc.stderr.strip()}")

        # 3. Validate temporary output before atomic promotion
        master_report = probe_media(tmp_master)
        streams = master_report.get("streams") or []
        v_streams = [s for s in streams if s.get("codec_type") == "video"]
        a_streams = [s for s in streams if s.get("codec_type") == "audio"]
        if len(v_streams) != 1 or len(a_streams) != 1:
            raise ValueError("Assembled master must contain exactly one video stream and one audio stream.")
        total_frames = count_decoded_video_frames(tmp_master)
        if total_frames != plan.total_frames:
            raise ValueError(
                f"Assembled frame count mismatch: expected {plan.total_frames}, got {total_frames}."
            )
        video_dur = float(v_streams[0].get("duration") or master_report["format"]["duration"])
        audio_dur = float(a_streams[0].get("duration") or master_report["format"]["duration"])
        one_frame_s = 1.0 / plan.fps
        av_delta = abs(video_dur - audio_dur)
        if av_delta > one_frame_s:
            raise ValueError(
                f"Audio/video end alignment out of tolerance: video={video_dur:.4f}s, audio={audio_dur:.4f}s (delta={av_delta:.4f}s)."
            )

        # 4. Atomic promote to immutable master path
        final_sha = sha256_file(tmp_master)
        final_bytes = tmp_master.stat().st_size
        try:
            os.link(tmp_master, output_path)
        except FileExistsError:
            if sha256_file(output_path) != final_sha:
                raise ValueError("Refusing to replace an existing master with different media.") from None
    finally:
        concat_list.unlink(missing_ok=True)
        if tmp_master.exists():
            tmp_master.unlink(missing_ok=True)

    return {
        "program_id": plan.program_id,
        "plan_hash": plan.plan_hash,
        "output_path": str(output_path),
        "output_sha256": final_sha,
        "bytes": final_bytes,
        "total_frames": total_frames,
        "video_duration_seconds": round(video_dur, 4),
        "audio_duration_seconds": round(audio_dur, 4),
        "av_delta_seconds": round(av_delta, 4),
        "chapters_assembled": verified_chapters,
        "ffprobe": master_report,
    }


def cleanup_abandoned_temps(work_dir: Path, *, suffix: str = ".tmp.mp4") -> list[str]:
    """Remove abandoned temporary assembly files without touching referenced chapter media."""
    removed = []
    if not work_dir.exists():
        return removed
    for item in work_dir.iterdir():
        if item.is_file() and item.name.endswith(suffix):
            item.unlink(missing_ok=True)
            removed.append(item.name)
    return removed


def join_scene_visuals(plan: ProgramPlan, media: dict, directory: Path) -> tuple[Path, Path]:
    """Join trusted renderer outputs by timeline order for the existing independent audio mixer."""
    from fractions import Fraction

    if set(media) != {chapter.chapter_id for chapter in plan.chapters}:
        raise ValueError("Missing or unexpected scene output")
    directory.mkdir(parents=True, exist_ok=False)
    entries = []
    for chapter in plan.chapters:
        item = media[chapter.chapter_id]
        source = Path(item["path"]).resolve(strict=True)
        if not item.get("sha256") or sha256_file(source) != item["sha256"]:
            raise ValueError("Scene output digest mismatch")
        videos = [s for s in probe_media(source)["streams"] if s["codec_type"] == "video"]
        if len(videos) != 1 or chapter.transition_overlap_ms:
            raise ValueError("Expected one video stream per hard-cut scene")
        stream = videos[0]
        if ((stream["width"], stream["height"], stream["codec_name"], stream["pix_fmt"]) !=
                (plan.width, plan.height, "h264", "yuv420p")
                or Fraction(stream["avg_frame_rate"]) != plan.fps
                or count_decoded_video_frames(source) != chapter.duration_frames):
            raise ValueError("Scene geometry, cadence or decoded duration differs from plan")
        # Use local numbered names only. Never expand generated file names as FFmpeg directives.
        name = f"part-{chapter.ordinal}.mp4"
        try:
            os.link(source, directory / name)
        except OSError:
            from shutil import copyfile
            copyfile(source, directory / name)
            if sha256_file(directory / name) != item["sha256"]:
                raise ValueError("Staged scene digest mismatch")
        entries.extend([f"file '{name}'", f"duration {chapter.duration_frames / plan.fps:.9f}"])
    listing = directory / "parts.txt"
    listing.write_text("\n".join(entries) + "\n", encoding="utf-8")
    video, thumbnail = directory / "visuals.mp4", directory / "thumbnail.png"
    base = ["ffmpeg", "-nostdin", "-v", "error", "-n"]
    subprocess.run(base + ["-f", "concat", "-safe", "1", "-i", str(listing),
                           "-map", "0:v:0", "-an", "-c:v", "copy", str(video)], check=True, timeout=300)
    if count_decoded_video_frames(video) != plan.total_frames:
        raise ValueError("Joined frame count differs from plan")
    subprocess.run(base + ["-i", str(video), "-frames:v", "1", str(thumbnail)], check=True, timeout=30)
    return video, thumbnail


def insert_recording(base: Path, source: Path, output: Path, *, sha256: str,
                     in_ms: int, out_ms: int, final_ms: int) -> dict:
    """Composite a previously cleared local recording over a trusted constant-rate master."""
    from fractions import Fraction

    if sha256_file(source) != sha256 or not (0 <= in_ms < out_ms and final_ms >= 0):
        raise ValueError("Invalid recording digest or range")
    master = next(s for s in probe_media(base)["streams"] if s["codec_type"] == "video")
    recording = next(s for s in probe_media(source)["streams"] if s["codec_type"] == "video")
    end = final_ms + out_ms - in_ms
    fps = Fraction(master["avg_frame_rate"])
    if out_ms > float(recording["duration"]) * 1000 or end > float(master["duration"]) * 1000:
        raise ValueError("Recording insertion exceeds video bounds")
    start_frame, end_frame = (round(ms * fps / 1000) for ms in (final_ms, end))
    if start_frame >= end_frame:
        raise ValueError("Empty frame range")
    w, h = int(master["width"]), int(master["height"])
    graph = (
        f"[1:v:0]trim=start={in_ms/1000}:end={out_ms/1000},setpts=PTS-STARTPTS,"
        f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p,"
        f"setpts=PTS+{start_frame}/({fps}*TB)[demo];"
        f"[0:v:0][demo]overlay=enable='gte(n,{start_frame})*lt(n,{end_frame})'[out]"
    )
    temp = output.with_name(f"{uuid4()}.mp4")
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-n", "-i", str(base), "-i", str(source),
                        "-filter_complex", graph, "-map", "[out]", "-map", "0:a?", "-c:a", "copy",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(temp)], check=True, timeout=600)
        if sha256_file(source) != sha256 or count_decoded_video_frames(temp) != count_decoded_video_frames(base):
            raise ValueError("Recording changed or output duration mismatch")
        os.link(temp, output)
    finally:
        temp.unlink(missing_ok=True)
    return {"source_sha256": sha256, "source_in_ms": in_ms, "source_out_ms": out_ms,
            "final_in_ms": round(start_frame * 1000 / fps), "final_out_ms": round(end_frame * 1000 / fps),
            "transforms": {"crop": None, "zoom": 1, "overlay": "opaque_fit", "width": w, "height": h}}


def composite_recordings(base: Path, records):
    from ..contracts import Error

    cursor = 0
    pairs = []
    for span, recording in records:
        destination = base.with_name(f"evidence-{uuid4()}.mp4")
        placement = span.transforms.get("final_in_ms", cursor)
        if type(placement) is not int or placement < cursor or set(span.transforms) - {"final_in_ms"}:
            raise Error("EVIDENCE_RANGE_INVALID", "Use ordered, non-overlapping full-frame recordings.", 422)
        try:
            pair = insert_recording(base, recording, destination, sha256=span.source_sha256,
                                    in_ms=span.in_ms, out_ms=span.out_ms, final_ms=placement)
        except (ValueError, OSError, subprocess.SubprocessError, StopIteration, KeyError) as exc:
            raise Error("EVIDENCE_MISMATCH", "Could not verify the recording insertion.", 409) from exc
        cursor = pair["final_out_ms"]
        pairs.append(pair | {"span_id": span.id, "events": span.event_tags})
        base = destination
    return base, pairs
