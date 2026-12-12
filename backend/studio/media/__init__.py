from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import threading
import time
import wave
import zipfile
from collections.abc import Callable
from pathlib import Path

from PIL import __version__ as pillow_version

from .animation import Animation, font_source
from .audio import (
    SAMPLE_RATE,
    VOICE_IDS,
    child_env,
    make_audio,
    run_local,
    speech_engine,
)
from .composition import (
    COMPOSITION_SCHEMA,
    STYLE_IDS,
    TEMPLATE_ID,
    TEMPLATE_VERSION,
    caption_cues,
    validate_plan,
    validate_timeline,
    vtt_time,
)
from .qa import validate_video

__all__ = [
    "COMPOSITION_SCHEMA",
    "STYLE_IDS",
    "TEMPLATE_ID",
    "TEMPLATE_VERSION",
    "VOICE_IDS",
    "render_video",
    "renderer_status",
    "rerender_project",
    "validate_video",
]

FILE_NAMES = {
    "video": "video.mp4",
    "qa": "qa.json",
    "manifest": "render_manifest.json",
    "thumbnail": "thumbnail.jpg",
    "captions": "captions.vtt",
    "project": "project.zip",
}
ENCODER_PRESETS = {"fast": "ultrafast", "balanced": "veryfast", "studio": "medium"}
TEMPLATE_SOURCES = (
    "__init__.py",
    "animation.py",
    "audio.py",
    "composition.py",
    "qa.py",
    "__main__.py",
)
PROGRESS = Callable[[int, int], None]


def _hash(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _write_json(path: Path, data: dict) -> None:
    path.write_text(
        json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
        + "\n",
        encoding="utf-8",
    )


def _settings(spec: dict, overrides: dict) -> dict:
    format_settings = spec["format"]
    known = {
        "width",
        "height",
        "fps",
        "codec",
        "voice_id",
        "music",
        "preset",
        "style_id",
        "concurrency",
        "crf",
        "narration",
        "caption",
    }
    if overrides.keys() - known:
        raise ValueError("Unsupported renderer settings were supplied")
    style = str(spec["style_id"]).strip().lower().replace("-", "_")
    allowed_styles = set(STYLE_IDS) | {"animated_documentary", "custom"}
    if style not in allowed_styles:
        raise ValueError("The selected animation style is unavailable")
    codec = overrides.get("codec", "h264")
    if codec != "h264":
        raise ValueError("The trusted renderer supports H.264 MP4 only")
    voice_id = overrides.get("voice_id", "system")
    music = overrides.get("music", "off")
    preset = str(overrides.get("preset", "balanced")).lower()
    if (
        not isinstance(voice_id, str)
        or not voice_id.strip()
        or music not in ("off", "original", "auto")
        or preset not in ENCODER_PRESETS
    ):
        raise ValueError("Unsupported voice, music or render preset")
    result = {
        "style_id": style,
        "codec": codec,
        "voice_id": voice_id,
        "music": music,
        "preset": preset,
    }
    for key, low, high, default_value in (
        ("width", 320, 2160, format_settings["width"]),
        ("height", 320, 2160, format_settings["height"]),
        ("fps", 12, 60, format_settings["fps"]),
        ("concurrency", 1, 8, 2),
        ("crf", 15, 32, 22),
    ):
        value = overrides.get(key, default_value)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{key} must be an integer between {low} and {high}")
        result[key] = value
    if result["width"] % 2 or result["height"] % 2:
        raise ValueError("H.264 dimensions must be even")
    for key in ("narration", "caption"):
        result[key] = overrides.get(key, True)
        if type(result[key]) is not bool:
            raise ValueError(f"{key} must be true or false")
    return result


def renderer_status() -> dict:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    try:
        codecs = (
            run_local([ffmpeg, "-hide_banner", "-encoders"], timeout=8)
            if ffmpeg
            else None
        )
        found = bool(
            codecs
            and codecs.returncode == 0
            and b"libx264" in codecs.stdout
            and b"AAC" in codecs.stdout
        )
    except (OSError, subprocess.TimeoutExpired):
        found = False
    ready = bool(ffmpeg and ffprobe and found)
    return {
        "ready": ready,
        "template_id": TEMPLATE_ID,
        "template_version": TEMPLATE_VERSION,
        "styles": list(STYLE_IDS) if ready else [],
        "unavailable_styles": {
            "animated_documentary": "Maps and licensed archival sources require a verified asset pipeline.",
            "complex_3d": "A verified 3D rendering and asset runtime is unavailable.",
        },
        "voice_engine": speech_engine(),
        "voice_ids": list(VOICE_IDS),
        "codec": "h264",
        "reason": None if ready else "Install FFmpeg with libx264/AAC and FFprobe.",
    }


def _encode(
    spec: dict,
    scenes: dict,
    ranges: list[tuple[int, int]],
    settings: dict,
    composition: Animation,
    cues: list[tuple[float, float, str]],
    timings: list[float | None],
    work: Path,
    on_progress: PROGRESS | None,
) -> None:
    fps, total = settings["fps"], ranges[-1][1]
    arguments = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s:v",
        f"{composition.width}x{composition.height}",
        "-r",
        str(fps),
        "-i",
        "pipe:0",
    ]
    audio = work / "audio.wav"
    if audio.is_file():
        arguments += [
            "-protocol_whitelist",
            "file",
            "-f",
            "wav",
            "-i",
            str(audio),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
        ]
    arguments += [
        "-filter_threads",
        str(settings["concurrency"]),
        "-vf",
        f"scale={settings['width']}:{settings['height']}:flags=lanczos",
        "-threads",
        str(settings["concurrency"]),
        "-c:v",
        "libx264",
        "-preset",
        ENCODER_PRESETS[settings["preset"]],
        "-crf",
        str(settings["crf"]),
        "-pix_fmt",
        "yuv420p",
        "-t",
        f"{total / fps:.6f}",
        "-movflags",
        "+faststart",
        str(work / FILE_NAMES["video"]),
    ]
    with (
        (work / "encoder.log").open("wb") as logs,
        subprocess.Popen(
            arguments,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=logs,
            env=child_env(),
        ) as process,
    ):
        timeout = threading.Timer(max(120, min(3600, total / fps * 22)), process.kill)
        timeout.daemon = True
        timeout.start()
        try:
            cue_index = 0
            if on_progress:
                on_progress(0, total)
            for index, (first, end) in enumerate(ranges):
                scene = spec["scenes"][index]
                for frame_number in range(first, end):
                    seconds = frame_number / fps
                    scene_time = (frame_number - first) / fps
                    while cue_index < len(cues) and cues[cue_index][1] <= seconds:
                        cue_index += 1
                    caption = ""
                    if cue_index < len(cues) and cues[cue_index][0] <= seconds:
                        caption = cues[cue_index][2]
                    image = composition.frame(
                        scenes[scene["id"]],
                        index,
                        len(ranges),
                        scene_time,
                        (frame_number + 1) / total,
                        caption,
                        scene_time < (timings[index] or 0),
                    )
                    process.stdin.write(image.tobytes())
                    if frame_number == min(max(1, fps // 2), total - 1):
                        image.save(work / FILE_NAMES["thumbnail"], quality=90)
                    if on_progress and (frame_number + 1) % fps == 0:
                        on_progress(frame_number + 1, total)
            process.stdin.close()
            if process.wait(timeout=90):
                raise RuntimeError("FFmpeg failed to encode the planned MP4")
            if on_progress and total % fps:
                on_progress(total, total)
        except (BrokenPipeError, subprocess.TimeoutExpired) as error:
            process.kill()
            raise RuntimeError("FFmpeg stopped before completing the render") from error
        except BaseException:
            process.kill()
            raise
        finally:
            timeout.cancel()


def _project(
    work: Path,
    spec: dict,
    plan: dict,
    settings: dict,
    manifest: dict,
    audio_info: dict,
    timings: list[float | None],
    warnings: list[str],
) -> None:
    sources = Path(__file__).resolve().parent
    audio = work / "audio.wav"
    with zipfile.ZipFile(
        work / FILE_NAMES["project"], "w", compression=zipfile.ZIP_DEFLATED
    ) as archive:
        for filename in TEMPLATE_SOURCES:
            archive.write(sources / filename, f"media/{filename}")
        archive.writestr(
            "project.json",
            json.dumps(
                {
                    "schema_version": "1.0.0",
                    "spec": spec,
                    "composition": plan,
                    "settings": settings,
                    "audio_info": audio_info,
                    "audio_sha256": _hash(audio) if audio.is_file() else None,
                    "speech_durations": timings,
                    "audio_warnings": warnings,
                },
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            ),
        )
        archive.writestr("requirements.txt", f"Pillow=={pillow_version}\n")
        archive.writestr(
            "README.txt",
            "Autonomous Video Studio vector template.\n"
            "Install the archived requirements and matching FFmpeg/FFprobe and system font versions.\n"
            "From the extracted directory run python -m media --project /path/to/project.zip --output rebuilt.\n"
            "The owned application can rerender a verified archive without importing code from it.\n"
            "Keep archive code and intermediates private until ready for release.\n",
        )
        archive.writestr(
            "asset_rights.json", json.dumps(manifest["asset_rights"], indent=2)
        )
        archive.write(work / FILE_NAMES["captions"], FILE_NAMES["captions"])
        if audio.is_file():
            archive.write(audio, "audio.wav")


def _render(
    spec: dict,
    output_dir: Path,
    options: dict,
    production_plan: dict | None,
    on_progress: PROGRESS | None,
    saved_audio: tuple[Path | None, list[float | None], dict, list[str]] | None,
) -> dict:
    started = time.monotonic()
    if not renderer_status()["ready"]:
        raise RuntimeError(
            "Trusted renderer requires FFmpeg with libx264/AAC and FFprobe"
        )
    settings = _settings(spec, options)
    fps = settings["fps"]
    ranges = validate_timeline(spec, fps)
    plan = validate_plan(spec, production_plan)
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    if any((output_dir / name).exists() for name in FILE_NAMES.values()):
        raise FileExistsError(
            "Render output paths must be new for each immutable video version"
        )

    with tempfile.TemporaryDirectory(prefix="avs-render-", dir=output_dir) as temporary:
        work = Path(temporary)
        if saved_audio is None:
            timings, audio_info, warnings = make_audio(
                spec, settings, work, work / "audio.wav"
            )
        else:
            saved_path, timings, audio_info, warnings = saved_audio
            if saved_path is not None:
                shutil.copyfile(saved_path, work / "audio.wav")
        cues = caption_cues(spec["scenes"], timings) if settings["caption"] else []
        text = "\n\n".join(
            f"{vtt_time(start)} --> {vtt_time(end)}\n{caption.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')}"
            for start, end, caption in cues
        )
        (work / FILE_NAMES["captions"]).write_text(
            f"WEBVTT\n\n{text}\n", encoding="utf-8"
        )
        scenes = {scene["scene_id"]: scene for scene in plan["scenes"]}
        animation = Animation(
            settings["width"],
            settings["height"],
            settings["style_id"],
            spec["title"],
            spec["topic"],
        )
        _encode(
            spec, scenes, ranges, settings, animation, cues, timings, work, on_progress
        )
        qa = validate_video(
            work / FILE_NAMES["video"],
            settings,
            spec["duration_target_seconds"],
            speech_expected=settings["narration"],
            technical_warnings=warnings,
        )
        if settings["narration"] and not any(timings):
            qa["passed"] = False
            qa["errors"].append(
                "Narration was enabled but no scene supplied playable narration."
            )
        qa["human_checks"] = [
            "Review claim substantiation, caption timing, visual legibility, and rights for release."
        ]
        qa["caption_timing"] = (
            "estimated_from_scene_speech_duration" if cues else "none"
        )
        _write_json(work / FILE_NAMES["qa"], qa)
        ffmpeg = run_local(
            ["ffmpeg", "-version"],
            timeout=8,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        fonts = [
            Path(source).name for bold in (False, True) if (source := font_source(bold))
        ]
        media_rights = {
            "artwork": "Original repository-owned programmatic artwork",
            "music": "Original programmatic score"
            if settings["music"] == "original"
            else "none",
            "sound_effects": "Original programmatic cues"
            if audio_info.get("sound_effects")
            else "none",
            "voice": "System speech voice; confirm license for intended distribution"
            if audio_info.get("voice")
            else "none",
            "fonts": fonts or ["Pillow packaged fallback"],
            "third_party_asset_downloads": [],
        }
        manifest = {
            "schema_version": "1.0.0",
            "template_id": TEMPLATE_ID,
            "template_version": TEMPLATE_VERSION,
            "composition": plan,
            "settings": settings,
            "audio": audio_info,
            "frame_count": ranges[-1][1],
            "raster_size": [animation.width, animation.height],
            "render_elapsed_seconds": round(time.monotonic() - started, 3),
            "ffmpeg": ffmpeg.stdout.splitlines()[0],
            "pillow": pillow_version,
            "source_sha256": {
                filename: _hash(Path(__file__).resolve().with_name(filename))
                for filename in TEMPLATE_SOURCES
            },
            "asset_rights": media_rights,
            "spec_sha256": hashlib.sha256(
                json.dumps(spec, sort_keys=True, ensure_ascii=False).encode("utf-8")
            ).hexdigest(),
            "files": {},
        }
        _project(work, spec, plan, settings, manifest, audio_info, timings, warnings)
        for kind, name in FILE_NAMES.items():
            if kind != "manifest":
                file = work / name
                manifest["files"][kind] = {
                    "name": name,
                    "sha256": _hash(file),
                    "bytes": file.stat().st_size,
                }
        _write_json(work / FILE_NAMES["manifest"], manifest)
        paths = {kind: output_dir / name for kind, name in FILE_NAMES.items()}
        for kind, path in paths.items():
            # Exclusive creation preserves immutable versions if callers mistakenly share an output directory.
            with (
                path.open("xb") as destination,
                (work / FILE_NAMES[kind]).open("rb") as source,
            ):
                shutil.copyfileobj(source, destination)
    return {"files": paths, "qa": qa, "manifest": manifest}


def render_video(
    spec: dict,
    output_dir: Path,
    *,
    options: dict | None = None,
    on_progress: PROGRESS | None = None,
    production_plan: dict | None = None,
) -> dict:
    """Render validated study data using studio-owned code only. A failed QA report never authorizes review."""
    return _render(spec, output_dir, options or {}, production_plan, on_progress, None)


def rerender_project(
    project_path: Path, output_dir: Path, *, on_progress: PROGRESS | None = None
) -> dict:
    """Replay a verified local studio archive without extracting or executing archived source code."""
    project_path = Path(project_path).resolve()
    with (
        zipfile.ZipFile(project_path) as archive,
        tempfile.TemporaryDirectory(prefix="avs-replay-") as temporary,
    ):
        index = archive.getinfo("project.json")
        if index.file_size > 1_000_000:
            raise ValueError("Render project manifest exceeds the supported size")
        model = json.loads(archive.read(index))
        if (
            model.get("schema_version") != "1.0.0"
            or model["composition"].get("template_version") != TEMPLATE_VERSION
        ):
            raise ValueError("Saved project requires an unsupported template version")
        audio_path = None
        if "audio.wav" in archive.namelist():
            audio = archive.getinfo("audio.wav")
            if audio.file_size > 58_000_000:
                raise ValueError("Saved audio exceeds the supported size")
            audio_path = Path(temporary) / "audio.wav"
            with archive.open(audio) as source, audio_path.open("xb") as destination:
                shutil.copyfileobj(source, destination)
            if model.get("audio_sha256") and model["audio_sha256"] != _hash(audio_path):
                raise ValueError(
                    "The archived narration and mix failed SHA-256 verification"
                )
            with wave.open(str(audio_path), "rb") as wav:
                expected_frames = round(
                    float(model["spec"]["duration_target_seconds"]) * SAMPLE_RATE
                )
                if wav.getparams()[:4] != (1, 2, SAMPLE_RATE, expected_frames):
                    raise ValueError(
                        "Archived audio does not match the studio PCM timeline"
                    )
        return _render(
            model["spec"],
            output_dir,
            model["settings"],
            model["composition"],
            on_progress,
            (
                audio_path,
                model["speech_durations"],
                model["audio_info"],
                model["audio_warnings"],
            ),
        )
