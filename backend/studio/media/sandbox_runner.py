"""Isolated RENDER WORKER executing cloud-authored video source archives (v2.0.0)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import wave
from array import array
from pathlib import Path

from ..contracts import Error, digest
from ..manifest import extract_entries, inspect_archive, validate_project_bundle
from . import ENCODER_PRESETS, FILE_NAMES, _settings, _write_json
from .audio import SAMPLE_RATE, child_env, run_local
from .composition import caption_cues, validate_timeline, vtt_time
from .project_python import python_sandbox_ready, run_project_python
from .qa import validate_video
from .render_socket import execute, socket_path, socket_status

REPO_ROOT = Path(__file__).resolve().parents[3]
RUNNER_SCRIPT = Path(__file__).resolve().with_name("web_render_runner.mjs")
PLAYWRIGHT_ENTRY = Path(os.environ["STUDIO_PLAYWRIGHT_ENTRY"]).resolve() if os.getenv("STUDIO_PLAYWRIGHT_ENTRY") else (
    REPO_ROOT / "web" / "node_modules" / "playwright" / "index.mjs"
)


def _hash(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def dynamic_renderer_status() -> dict:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if socket_path():
        status = socket_status()
        web = bool(ffmpeg and ffprobe and status.get("web_canvas") is True)
        python = bool(ffmpeg and ffprobe and status.get("python_frame") is True)
        return {
            "ready": web and python,
            "web_canvas_ready": web,
            "python_frame_ready": python,
            "node": None,
            "playwright": web,
            "execution_boundary": "render_socket_v1",
        }
    node = shutil.which("node")
    playwright_ready = PLAYWRIGHT_ENTRY.is_file() and RUNNER_SCRIPT.is_file()
    python_ready = bool(ffmpeg and ffprobe and python_sandbox_ready())
    browser_ready = bool(ffmpeg and ffprobe and node and playwright_ready)
    return {
        "ready": browser_ready or python_ready,
        "web_canvas_ready": browser_ready,
        "python_frame_ready": python_ready,
        "node": node,
        "playwright": playwright_ready,
        "execution_boundary": "development",
    }


def _mix_audio_timeline(
    spec: dict,
    asset_inventory: dict,
    project_dir: Path,
    work_dir: Path,
    settings: dict,
    *,
    run_audio_script: bool = True,
) -> tuple[Path | None, list[float | None], dict, list[str]]:
    """Build final 48kHz audio track from brokered narration stems + agent-authored music/SFX."""
    duration = float(spec["duration_target_seconds"])
    total_frames = round(duration * SAMPLE_RATE)
    warnings: list[str] = []
    if asset_inventory.get("fallback_notice"):
        warnings.append(asset_inventory["fallback_notice"])

    narration_assets = [a for a in asset_inventory.get("assets", []) if a.get("kind") == "narration"]
    music_wav = project_dir / "audio" / "music.wav"
    sfx_wav = project_dir / "audio" / "sfx.wav"
    direct_mix = project_dir / "audio" / "final_mix.wav"

    audio_script = project_dir / "src" / "audio_gen.py"
    if not audio_script.is_file():
        audio_script = project_dir / "audio_gen.py"
    has_authored_stems = direct_mix.is_file() or (music_wav.is_file() and sfx_wav.is_file())
    if run_audio_script and audio_script.is_file() and not has_authored_stems:
        (project_dir / "audio").mkdir(parents=True, exist_ok=True)
        run_project_python(
            project_dir, audio_script,
            ["--out-dir", "/job/output", "--duration", str(duration), "--spec", "video_spec.json"],
            {path.name: path for path in (music_wav, sfx_wav, direct_mix)},
            timeout=60,
        )

    if direct_mix.is_file() and direct_mix.stat().st_size > 44:
        norm_out = work_dir / "audio.wav"
        res = run_local(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-protocol_whitelist",
                "file",
                "-f",
                "wav",
                "-i",
                str(direct_mix),
                "-af",
                "loudnorm=I=-16:TP=-1.5:LRA=8",
                "-t",
                f"{duration:.6f}",
                "-ar",
                str(SAMPLE_RATE),
                "-ac",
                "1",
                str(norm_out),
            ],
            timeout=30,
        )
        if res.returncode == 0 and norm_out.is_file():
            timings = [a.get("duration_seconds") for a in narration_assets] or [None] * len(spec["scenes"])
            return norm_out, timings, {
                "mode": "project_final_mix",
                "tts_provider": asset_inventory.get("tts_provider"),
                "fallback_used": asset_inventory.get("fallback_used", False),
            }, warnings

    has_narration = bool(settings.get("narration") and narration_assets)
    has_music = bool(settings.get("music", "auto") != "off" and music_wav.is_file() and music_wav.stat().st_size > 44)
    has_sfx = bool(sfx_wav.is_file() and sfx_wav.stat().st_size > 44)

    if not (has_narration or has_music or has_sfx):
        if settings.get("narration"):
            raise Error("RENDER_FAILED", "Narration was requested but no narration stems were synthesized.", 422)
        return None, [None] * len(spec["scenes"]), {"mode": "silent"}, warnings

    def read_pcm_mono(path: Path) -> array:
        norm = work_dir / f"norm_{path.stem}.wav"
        conv = run_local(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-protocol_whitelist",
                "file",
                "-f",
                "wav",
                "-i",
                str(path),
                "-ar",
                str(SAMPLE_RATE),
                "-ac",
                "1",
                "-f",
                "s16le",
                str(norm),
            ],
            timeout=25,
        )
        if conv.returncode or not norm.is_file():
            return array("h")
        data = norm.read_bytes()
        arr = array("h")
        arr.frombytes(data[: len(data) - (len(data) % 2)])
        return arr

    timeline_voice = [0.0] * total_frames
    speech_active = [False] * total_frames
    scene_timings: dict[str, float] = {}

    for asset in narration_assets:
        stem_path = (project_dir / asset["path"]).resolve()
        if not stem_path.is_relative_to(project_dir.resolve()):
            raise Error("ARTIFACT_INVALID", "The narration inventory contains an invalid stem path.", 422)
        if not stem_path.is_file():
            continue
        samples = read_pcm_mono(stem_path)
        start_idx = max(0, round(float(asset["start_seconds"]) * SAMPLE_RATE))
        scene_timings[asset["scene_id"]] = len(samples) / SAMPLE_RATE
        for i, val in enumerate(samples):
            pos = start_idx + i
            if pos >= total_frames:
                break
            timeline_voice[pos] += val
            if abs(val) > 80:
                speech_active[pos] = True

    timings = [scene_timings.get(scene["id"]) for scene in spec["scenes"]]
    music_samples = read_pcm_mono(music_wav) if has_music else array("h")
    sfx_samples = read_pcm_mono(sfx_wav) if has_sfx else array("h")

    mixed_wav = work_dir / "audio_raw.wav"
    with wave.open(str(mixed_wav), "wb") as out:
        out.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        chunk = array("h")
        duck_gain = 0.55
        for idx in range(total_frames):
            target_duck = 0.24 if speech_active[idx] else 0.58
            duck_gain += (target_duck - duck_gain) * 0.002
            v = timeline_voice[idx]
            m = (music_samples[idx] * duck_gain) if idx < len(music_samples) else 0.0
            s = (sfx_samples[idx] * (0.55 if speech_active[idx] else 0.90)) if idx < len(sfx_samples) else 0.0
            chunk.append(max(-32767, min(32767, round(v + m + s))))
            if len(chunk) >= 16384:
                out.writeframesraw(chunk.tobytes())
                chunk = array("h")
        if chunk:
            out.writeframesraw(chunk.tobytes())

    final_audio = work_dir / "audio.wav"
    norm_res = run_local(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-i",
            str(mixed_wav),
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=8",
            "-t",
            f"{duration:.6f}",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "1",
            str(final_audio),
        ],
        timeout=30,
    )
    if norm_res.returncode or not final_audio.is_file():
        raise Error("RENDER_FAILED", "Audio mixing and loudness normalization failed.", 422)

    audio_info = {
        "mode": "stems_mixed",
        "tts_provider": asset_inventory.get("tts_provider"),
        "fallback_used": asset_inventory.get("fallback_used", False),
        "music_stem": has_music,
        "sfx_stem": has_sfx,
        "narration_stems": len(narration_assets),
    }
    return final_audio, timings, audio_info, warnings


def _render_web_canvas(
    project_dir: Path,
    manifest: dict,
    settings: dict,
    duration: float,
    audio_path: Path | None,
    work_dir: Path,
    on_progress=None,
) -> Path:
    entry = "index.html"
    if not (project_dir / entry).is_file():
        raise Error("SOURCE_UNVERIFIED", "web_canvas project is missing index.html at project root.", 422)

    out_video = work_dir / FILE_NAMES["video"]
    out_thumb = work_dir / FILE_NAMES["thumbnail"]
    out_log = work_dir / "render-log.txt"
    timeout_sec = max(120, min(1800, round(duration * 12)))
    if socket_path():
        execute(
            project_dir, {path.name: path for path in (out_video, out_thumb)},
            profile="web_canvas", timeout=timeout_sec, audio=audio_path,
            settings={
                "width": settings["width"], "height": settings["height"], "fps": settings["fps"],
                "duration": duration, "crf": settings["crf"], "concurrency": settings["concurrency"],
                "preset": ENCODER_PRESETS[settings["preset"]],
            },
        )
        if not out_video.is_file() or not out_thumb.is_file():
            raise Error("RENDER_FAILED", "The isolated browser did not return the requested media.", 422)
        out_log.write_text("The isolated Chromium runtime returned the requested media.\n", encoding="utf-8")
        if on_progress:
            total = max(1, round(duration * settings["fps"]))
            on_progress(total, total)
        return out_video
    if not PLAYWRIGHT_ENTRY.is_file() or not RUNNER_SCRIPT.is_file() or not shutil.which("node"):
        raise Error("RUNTIME_NOT_READY", "Playwright and Node are required for web_canvas rendering.", 503)
    cmd = [
        shutil.which("node"),
        str(RUNNER_SCRIPT),
        "--project-dir",
        str(project_dir),
        "--entry",
        entry,
        "--out-video",
        str(out_video),
        "--out-thumb",
        str(out_thumb),
        "--out-log",
        str(out_log),
        "--width",
        str(settings["width"]),
        "--height",
        str(settings["height"]),
        "--fps",
        str(settings["fps"]),
        "--duration",
        str(duration),
        "--crf",
        str(settings["crf"]),
        "--preset",
        ENCODER_PRESETS[settings["preset"]],
        "--concurrency",
        str(settings["concurrency"]),
        "--playwright-entry",
        str(PLAYWRIGHT_ENTRY),
    ]
    if audio_path and audio_path.is_file():
        cmd.extend(["--audio", str(audio_path)])

    runner_env = child_env(NO_PROXY="127.0.0.1,localhost")
    for env_key in ("LOCALAPPDATA", "PLAYWRIGHT_BROWSERS_PATH", "HOME", "USERPROFILE"):
        if os.getenv(env_key):
            runner_env[env_key] = os.environ[env_key]

    with subprocess.Popen(
        cmd,
        cwd=str(project_dir),
        env=runner_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as proc:
        start = time.monotonic()
        assert proc.stdout is not None
        for line in proc.stdout:
            if line.startswith("AVS_PROGRESS ") and on_progress:
                parts = line.strip().split()
                if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
                    on_progress(int(parts[1]), int(parts[2]))
            if time.monotonic() - start > timeout_sec:
                proc.kill()
                raise Error("RENDER_FAILED", "web_canvas render timed out.", 422)
        stderr_out = proc.stderr.read() if proc.stderr else ""
        rc = proc.wait(timeout=15)
        if rc != 0 or not out_video.is_file():
            log_text = out_log.read_text("utf-8", errors="replace") if out_log.is_file() else ""
            raise Error(
                "RENDER_FAILED",
                f"web_canvas render failed (exit {rc}): {(stderr_out + '\n' + log_text)[-800:]}",
                422,
            )
    return out_video


def _render_python_frame(
    project_dir: Path,
    manifest: dict,
    settings: dict,
    duration: float,
    audio_path: Path | None,
    work_dir: Path,
) -> Path:
    cmd_str = manifest["runtime"]["render_command"]
    match = re.search(r"([A-Za-z0-9_./-]+\.py)\b", cmd_str)
    script_rel = match.group(1) if match else "src/main.py"
    script_path = (project_dir / script_rel).resolve()
    if not script_path.is_relative_to(project_dir.resolve()) or not script_path.is_file():
        raise Error("SOURCE_UNVERIFIED", f"Python render entrypoint not found inside archive: {script_rel}", 422)

    raw_video = work_dir / "raw_python.mp4"
    out_video = work_dir / FILE_NAMES["video"]
    out_thumb = work_dir / FILE_NAMES["thumbnail"]
    out_log = work_dir / "render-log.txt"

    run_project_python(
        project_dir, script_path,
        [
            "--output",
            "/job/output/raw_python.mp4",
            "--width",
            str(settings["width"]),
            "--height",
            str(settings["height"]),
            "--fps",
            str(settings["fps"]),
            "--duration",
            str(duration),
        ],
        {raw_video.name: raw_video},
        timeout=max(120, min(1800, round(duration * 12))),
    )
    if not raw_video.is_file():
        raise Error("SOURCE_UNVERIFIED", "Generated Python did not return a video file.", 422)
    probe = run_local(
        ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-f", "mov",
         "-select_streams", "v:0", "-show_entries", "stream=width,height",
         "-of", "csv=p=0", str(raw_video)],
        timeout=25,
    )
    if probe.returncode or probe.stdout.strip() != f"{settings['width']},{settings['height']}".encode():
        raise Error("RENDER_FAILED", "Generated Python must render at the requested dimensions.", 422)
    out_log.write_text("The isolated Python runtime returned the requested video file.\n", encoding="utf-8")

    ff_args = [
        "ffmpeg",
        "-nostdin",
        "-hide_banner",
        "-v",
        "error",
        "-y",
        "-protocol_whitelist",
        "file",
        "-f",
        "mov",
        "-i",
        str(raw_video),
    ]
    if audio_path and audio_path.is_file():
        ff_args += ["-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "160k"]
    ff_args += [
        "-r",
        str(settings["fps"]),
        "-c:v",
        "libx264",
        "-preset",
        ENCODER_PRESETS[settings["preset"]],
        "-crf",
        str(settings["crf"]),
        "-pix_fmt",
        "yuv420p",
        "-t",
        f"{duration:.6f}",
        "-movflags",
        "+faststart",
        str(out_video),
    ]
    enc = run_local(ff_args, timeout=120)
    if enc.returncode or not out_video.is_file():
        raise Error("RENDER_FAILED", f"FFmpeg final encode failed: {enc.stderr.decode(errors='replace')[-500:]}", 422)
    run_local(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(out_video), "-ss", "0.5", "-vframes", "1", str(out_thumb)],
        timeout=20,
    )
    return out_video


def render_authored_project(
    spec: dict,
    manifest_raw: bytes | dict,
    archive_bytes: bytes,
    output_dir: Path,
    *,
    options: dict | None = None,
    asset_inventory: dict | None = None,
    stems_dir: Path | None = None,
    cloud_mp4_bytes: bytes | None = None,
    preserved_visuals: tuple[Path, Path] | None = None,
    base_audio_project: Path | None = None,
    authored_spec: dict | None = None,
    on_progress=None,
) -> dict:
    """Validate and execute a cloud-authored v2.0.0 video project inside an isolated temporary sandbox."""
    started = time.monotonic()
    settings = _settings(spec, options or {})
    # _settings converts "music" — restore "auto" if requested
    if (options or {}).get("music") == "auto":
        settings["music"] = "auto"
    validate_timeline(spec, settings["fps"])
    duration = float(spec["duration_target_seconds"])

    manifest, entries = validate_project_bundle(manifest_raw, archive_bytes)
    engine = manifest["runtime"]["engine"]

    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    if any((output_dir / name).exists() for name in FILE_NAMES.values()):
        raise FileExistsError("Render output paths must be new for each immutable video version")

    inventory = asset_inventory or {"assets": [], "tts_provider": "none"}

    with tempfile.TemporaryDirectory(prefix="avs-sbx-") as tmp:
        work_dir = Path(tmp)
        project_dir = work_dir / "project"
        extract_entries(entries, project_dir)
        # Ensure project always has fresh video_spec.json & settings.json inside sandbox
        if not (project_dir / "video_spec.json").is_file():
            _write_json(project_dir / "video_spec.json", authored_spec or spec)
        if preserved_visuals or not (project_dir / "settings.json").is_file():
            _write_json(project_dir / "settings.json", settings)
        # Copy brokered narration stems into project_dir/assets/audio/
        if stems_dir and stems_dir.is_dir():
            dest_audio = project_dir / "assets" / "audio"
            dest_audio.mkdir(parents=True, exist_ok=True)
            for wav_file in stems_dir.glob("*.wav"):
                shutil.copy2(wav_file, dest_audio / wav_file.name)
        if base_audio_project:
            base_entries = inspect_archive(base_audio_project.read_bytes())
            for filename in ("audio/music.wav", "audio/sfx.wav"):
                if filename in base_entries:
                    target = project_dir / filename
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(base_entries[filename])

        used_cloud_mp4 = False
        timings = [a.get("duration_seconds") for a in inventory.get("assets", [])] or [None] * len(spec["scenes"])
        audio_info: dict = {"mode": "cloud_rendered"}
        warnings: list[str] = []

        if cloud_mp4_bytes and manifest.get("render_mode") == "managed_cloud":
            cloud_video = work_dir / FILE_NAMES["video"]
            cloud_video.write_bytes(cloud_mp4_bytes)
            cloud_qa = validate_video(
                cloud_video,
                settings,
                duration,
                speech_expected=settings["narration"],
            )
            if cloud_qa.get("passed"):
                used_cloud_mp4 = True
                run_local(
                    [
                        "ffmpeg",
                        "-nostdin",
                        "-v",
                        "error",
                        "-y",
                        "-i",
                        str(cloud_video),
                        "-ss",
                        "0.5",
                        "-vframes",
                        "1",
                        str(work_dir / FILE_NAMES["thumbnail"]),
                    ],
                    timeout=20,
                )
                (work_dir / "render-log.txt").write_text("Verified managed_cloud MP4 directly.\n", encoding="utf-8")

        if not used_cloud_mp4:
            audio_path, timings, audio_info, warnings = _mix_audio_timeline(
                spec, inventory, project_dir, work_dir, settings, run_audio_script=not preserved_visuals
            )
            if preserved_visuals:
                video, thumbnail = preserved_visuals
                if audio_path is None or audio_info["mode"] == "project_final_mix":
                    raise Error("UNSUPPORTED_CAPABILITY", "This project cannot remix narration independently.", 422)
                mux = run_local(
                    ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(video), "-i", str(audio_path),
                     "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
                     "-movflags", "+faststart", str(work_dir / FILE_NAMES["video"])],
                    timeout=90,
                )
                if mux.returncode:
                    raise Error("RENDER_FAILED", "The revised narration could not be muxed with the base video.", 422)
                shutil.copyfile(thumbnail, work_dir / FILE_NAMES["thumbnail"])
                (work_dir / "render-log.txt").write_text("Copied the base video stream and remixed audio.\n", "utf-8")
            elif engine == "web_canvas":
                _render_web_canvas(project_dir, manifest, settings, duration, audio_path, work_dir, on_progress)
            elif engine == "python_frame":
                _render_python_frame(project_dir, manifest, settings, duration, audio_path, work_dir)
            else:
                raise Error("UNSUPPORTED_CAPABILITY", f"Engine {engine} is not installed on this render worker.", 503)

        cues = caption_cues(spec["scenes"], timings) if settings["caption"] else []
        vtt_body = "\n\n".join(
            f"{vtt_time(start)} --> {vtt_time(end)}\n{text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')}"
            for start, end, text in cues
        )
        (work_dir / FILE_NAMES["captions"]).write_text(f"WEBVTT\n\n{vtt_body}\n", encoding="utf-8")

        inv = asset_inventory or {}
        if (inv.get("audio_qa") or {}).get("warnings"):
            warnings.extend(w for w in inv["audio_qa"]["warnings"] if w not in warnings)
        qa = validate_video(
            work_dir / FILE_NAMES["video"],
            settings,
            duration,
            speech_expected=settings["narration"],
            technical_warnings=warnings,
        )
        qa["authored_source_verified"] = True
        qa["generated_source_count"] = len(manifest["generated_source_files"])
        qa["generated_source_files"] = [item["path"] for item in manifest["generated_source_files"]]
        qa["render_mode"] = "managed_cloud" if used_cloud_mp4 else "hybrid"
        qa["engine"] = engine
        qa["audio_info"] = audio_info | {
            "stem_qa": inv.get("audio_qa"),
            "voice_config": inv.get("voice_config_snapshot"),
            "speaker_cast": inv.get("speaker_cast_snapshot"),
        }
        qa["human_checks"] = [
            "Review claim substantiation, visual scene fidelity, audio mix, caption safe-zones, and rights."
        ]
        _write_json(work_dir / FILE_NAMES["qa"], qa)

        # Save reproducible self-contained project.zip including mounted stems + inventory
        if preserved_visuals:
            _write_json(project_dir / "audio_revision_spec.json", spec)
            _write_json(project_dir / "audio_revision_inventory.json", inventory)
        if inv.get("licensed_assets"):
            _write_json(project_dir / "authorized_asset_inventory.json", inv["licensed_assets"])
        self_contained_zip = work_dir / FILE_NAMES["project"]
        shutil.make_archive(str(self_contained_zip.with_suffix("")), "zip", root_dir=project_dir)

        render_manifest = {
            "schema_version": "2.0.0",
            "engine": engine,
            "render_mode": qa["render_mode"],
            "execution_boundary": (
                "managed_provider" if used_cloud_mp4 else "media_remux" if preserved_visuals
                else "render_socket_v1" if socket_path() else "development"
            ),
            "remote_session_id": manifest["remote_session_id"],
            "provider_id": manifest["provider_id"],
            "provider_model_id": manifest["provider_model_id"],
            "settings": settings,
            "audio": audio_info,
            "generated_source_files": manifest["generated_source_files"],
            "assets": manifest.get("assets", []),
            **({"licensed_assets": inv["licensed_assets"]} if inv.get("licensed_assets") else {}),
            "render_elapsed_seconds": round(time.monotonic() - started, 3),
            "files": {},
            **({"source_video_spec_sha256": manifest["video_spec_sha256"], "video_spec_sha256": digest(spec),
                "visual_stream_reused": True} if preserved_visuals else {}),
        }

        copied: dict[str, Path] = {}
        export_map = {**FILE_NAMES, "render_log": "render-log.txt"}
        for kind, name in export_map.items():
            src = work_dir / name
            if kind != "manifest" and src.is_file():
                render_manifest["files"][kind] = {
                    "name": name,
                    "sha256": _hash(src),
                    "bytes": src.stat().st_size,
                }
        _write_json(work_dir / FILE_NAMES["manifest"], render_manifest)
        for kind, name in export_map.items():
            src = work_dir / name
            if src.is_file():
                dst = output_dir / name
                with dst.open("xb") as df, src.open("rb") as sf:
                    shutil.copyfileobj(sf, df)
                copied[kind] = dst

    return {"files": copied, "qa": qa, "manifest": render_manifest, "production_manifest": manifest}


def rerender_authored_project(
    project_zip_path: Path,
    output_dir: Path,
    *,
    options: dict | None = None,
    on_progress=None,
) -> dict:
    """Re-execute a saved self-contained v2 project.zip without calling Stage 1 or Stage 2."""
    archive_bytes = Path(project_zip_path).read_bytes()
    entries = inspect_archive(archive_bytes)
    if "video_spec.json" not in entries or "settings.json" not in entries:
        raise Error("SOURCE_UNVERIFIED", "Saved project.zip is missing bundled video_spec.json or settings.json.", 422)
    spec = json.loads(entries["video_spec.json"].decode("utf-8"))
    saved_settings = json.loads(entries["settings.json"].decode("utf-8"))
    merged_options = {
        key: saved_settings[key]
        for key in ("width", "height", "fps", "concurrency", "crf", "codec", "narration", "caption", "music", "preset", "voice_id")
        if key in saved_settings
    }
    if options:
        merged_options.update(options)

    # Construct synthetic v2 manifest from the self-contained archive entries if outer manifest isn't bundled
    engine = "web_canvas" if "index.html" in entries else "python_frame"
    src_files = [
        {"path": p, "sha256": hashlib.sha256(c).hexdigest(), "purpose": "saved authored source"}
        for p, c in sorted(entries.items())
        if Path(p).suffix.lower() in {".html", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".css", ".py"}
    ]
    if not src_files:
        raise Error("SOURCE_UNVERIFIED", "Saved project.zip contains no executable source files.", 422)

    synthetic_manifest = {
        "schema_version": "2.0.0",
        "job_id": spec.get("job_id") or "00000000-0000-4000-8000-000000000000",
        "attempt_id": "00000000-0000-4000-8000-000000000001",
        "video_spec_sha256": hashlib.sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
        "director_brief_sha256": hashlib.sha256(b"rerender").hexdigest(),
        "provider_id": "rerender",
        "provider_model_id": "saved-archive",
        "remote_session_id": "saved-archive",
        "runtime": {
            "engine": engine,
            "version": "1.0.0",
            "render_command": "avs-web-render --entry index.html" if engine == "web_canvas" else "python src/main.py",
            "working_directory": ".",
            "output": "video.mp4",
        },
        "generated_source_files": src_files,
        "assets": [],
        "requested_settings": merged_options,
        "applied_settings": merged_options,
        "render_mode": "hybrid",
        "status": "project_ready",
        "rendered_mp4_sha256": None,
        "source_artifact_sha256": hashlib.sha256(archive_bytes).hexdigest(),
    }
    narration_assets = [
        {
            "path": p,
            "kind": "narration",
            "scene_id": s["id"],
            "start_seconds": s["start_seconds"],
            "end_seconds": s["end_seconds"],
        }
        for s, p in zip(
            spec.get("scenes", []),
            sorted(k for k in entries if k.startswith("assets/audio/") and k.endswith(".wav")),
        )
    ]
    inventory = {"assets": narration_assets, "tts_provider": "archived_stems"}
    if "audio_revision_spec.json" in entries and "audio_revision_inventory.json" in entries:
        spec = json.loads(entries["audio_revision_spec.json"].decode("utf-8"))
        inventory = json.loads(entries["audio_revision_inventory.json"].decode("utf-8"))
    return render_authored_project(
        spec,
        synthetic_manifest,
        archive_bytes,
        output_dir,
        options=merged_options,
        asset_inventory=inventory,
        on_progress=on_progress,
    )

