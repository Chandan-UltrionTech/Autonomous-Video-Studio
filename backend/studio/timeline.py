"""Canonical Hybrid Video Timeline validation, compilation, and rendering."""

from __future__ import annotations

import json
import wave
from array import array
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import func, select

from .contracts import Error, read_contract_schema
from .creative_qa import evaluate_creative_qa
from .db import Artifact, Job, MediaAsset, Project, StageArtifact, TimelineRevision, Version, lock_row, now, uid
from .manifest import extract_entries, inspect_archive
from .media import ENCODER_PRESETS
from .media.audio import SAMPLE_RATE, run_local
from .media.composition import caption_cues, frame_index, vtt_time
from .media.qa import validate_video
from .media.sandbox_runner import _render_web_canvas, dynamic_renderer_status
from .storage import artifact_path, file_hash, store_file
from .workflow import audit, revoke_reviews


def timeline_schema() -> dict:
    return read_contract_schema("TIMELINE.schema.json")


def build_dependency_graph(timeline: dict[str, Any]) -> list[dict[str, Any]]:
    deps: list[dict[str, Any]] = []
    clip_node_ids: list[str] = []
    audio_node_ids: list[str] = []
    for track in timeline.get("tracks", []):
        for clip in track.get("clips", []):
            ref = clip.get("source_ref") or {}
            upstream = [
                f"{k}:{v}"
                for k, v in ref.items()
                if k in {"artifact_id", "asset_id", "operation_id", "scene_id"} and v
            ]
            deps.append({"node_id": clip["id"], "node_kind": "clip", "depends_on": upstream})
            if track["kind"] in {"narration", "music", "sfx"}:
                audio_node_ids.append(clip["id"])
            else:
                clip_node_ids.append(clip["id"])
    caption_deps = sorted(
        {
            f"scene_id:{cue['scene_id']}"
            for cue in (timeline.get("captions") or {}).get("cues", [])
            if cue.get("scene_id")
        }
    )
    deps.append({"node_id": "captions", "node_kind": "caption", "depends_on": caption_deps})
    deps.append({"node_id": "audio_mix", "node_kind": "audio_mix", "depends_on": audio_node_ids})
    deps.append(
        {
            "node_id": "final_render",
            "node_kind": "final_render",
            "depends_on": clip_node_ids + ["captions", "audio_mix"],
        }
    )
    return deps


def validate_timeline_document(
    session,
    workspace_id: str,
    timeline: dict[str, Any],
) -> dict[str, Any]:
    """Validate timeline JSON schema, frame-exact math, transition geometry, and asset rights."""
    doc = json.loads(json.dumps(timeline))
    doc["dependencies"] = build_dependency_graph(doc)
    try:
        Draft202012Validator(timeline_schema(), format_checker=FormatChecker()).validate(doc)
    except ValidationError as exc:
        raise Error("INVALID_REQUEST", f"Timeline validation failed: {exc.message}", 422) from None

    total_frames = int(doc["total_frames"])
    clips_by_id: dict[str, tuple[str, dict[str, Any]]] = {}
    allowed_clip_types = {
        "video": {"source_coded", "video_clip", "image"},
        "overlay": {"text_graphic", "image"},
        "caption": {"text_graphic"},
        "narration": {"audio_stem"},
        "music": {"music", "audio_stem"},
        "sfx": {"sfx", "audio_stem"},
    }

    for track in doc["tracks"]:
        kind = track["kind"]
        for clip in track["clips"]:
            cid = clip["id"]
            if cid in clips_by_id:
                raise Error("INVALID_REQUEST", f"Duplicate timeline clip ID: {cid}", 422)
            if clip["clip_type"] not in allowed_clip_types[kind]:
                raise Error(
                    "INVALID_REQUEST",
                    f"Clip type '{clip['clip_type']}' is incompatible with '{kind}' track.",
                    422,
                )
            if clip["source_out_frame"] <= clip["source_in_frame"]:
                raise Error("INVALID_REQUEST", f"Clip '{cid}' has an invalid source trim range.", 422)
            if clip["start_frame"] + clip["duration_frames"] > total_frames:
                raise Error("INVALID_REQUEST", f"Clip '{cid}' extends past timeline total_frames.", 422)
            ref = clip["source_ref"]
            if ref["kind"] == "media_asset":
                aid = ref.get("asset_id")
                asset = session.get(MediaAsset, aid) if aid else None
                proj = session.get(Project, asset.project_id) if asset else None
                if asset is None or proj is None or proj.workspace_id != workspace_id:
                    raise Error("NOT_FOUND", f"Referenced media asset '{aid}' was not found in this workspace.", 404)
                if asset.rights != "authorized_reuse":
                    raise Error(
                        "REFERENCE_REUSE_REQUIRED",
                        f"Media asset '{asset.label}' is marked inspiration_only and cannot be placed on timeline.",
                        422,
                    )
            elif ref["kind"] == "agent_project":
                art_id = ref.get("artifact_id")
                art = session.scalar(
                    select(Artifact).join(Version).join(Job).where(Artifact.id == art_id, Job.workspace_id == workspace_id)
                )
                if art is None:
                    raise Error("NOT_FOUND", f"Source project artifact '{art_id}' was not found.", 404)
            elif ref["kind"] == "stage_artifact":
                s_id = ref.get("artifact_id")
                s_art = session.scalar(
                    select(StageArtifact).join(Job).where(StageArtifact.id == s_id, Job.workspace_id == workspace_id)
                )
                if s_art is None:
                    raise Error("NOT_FOUND", f"Stage audio artifact '{s_id}' was not found.", 404)
            clips_by_id[cid] = (kind, clip)

    for tr in doc.get("transitions", []):
        src = clips_by_id.get(tr["from_clip_id"])
        dst = clips_by_id.get(tr["to_clip_id"])
        if not src or not dst or src[0] != "video" or dst[0] != "video":
            raise Error("INVALID_REQUEST", "Transitions must connect two clips on a video track.", 422)
        d_frames = int(tr["duration_frames"])
        if d_frames >= min(src[1]["duration_frames"], dst[1]["duration_frames"]):
            raise Error("INVALID_REQUEST", "Transition duration must be shorter than both connected clips.", 422)

    for cue in doc["captions"]["cues"]:
        if cue["end_frame"] <= cue["start_frame"] or cue["end_frame"] > total_frames:
            raise Error("INVALID_REQUEST", f"Caption cue '{cue['id']}' has invalid frame bounds.", 422)

    return doc


def build_timeline_from_job(session, job: Job) -> dict[str, Any]:
    """Construct a canonical TimelineDocument from a Job's active version, spec, and narration artifacts."""
    if not job.spec:
        raise Error("SPEC_INVALID", "This job has no validated VideoSpec yet.", 422)
    render_cfg = job.applied.get("render") or {"width": 720, "height": 1280, "fps": 24, "crf": 22}
    fps = int(render_cfg.get("fps") or 24)
    width = int(render_cfg.get("width") or 720)
    height = int(render_cfg.get("height") or 1280)
    total_frames = max(1, frame_index(float(job.spec["duration_target_seconds"]), fps))

    version = session.get(Version, job.active_version_id) if job.active_version_id else None
    motion = version and version.qa.get("engine") in {"manim", "remotion"}
    agent_art = (
        session.scalar(select(Artifact).where(Artifact.version_id == version.id, Artifact.kind == ("project" if motion else "agent_project")))
        if version
        else None
    )
    if agent_art is None and version is not None:
        agent_art = session.scalar(select(Artifact).where(Artifact.version_id == version.id, Artifact.kind == "project"))

    stage_arts = {
        row.scene_id: row
        for row in session.scalars(
            select(StageArtifact).where(StageArtifact.job_id == job.id).order_by(StageArtifact.created_at)
        )
    }

    video_clips: list[dict[str, Any]] = []
    narration_clips: list[dict[str, Any]] = []
    transitions: list[dict[str, Any]] = []
    scenes = job.spec.get("scenes") or []
    speech_durations: list[float | None] = []

    for idx, scene in enumerate(scenes):
        start_f = max(0, min(total_frames - 1, frame_index(float(scene["start_seconds"]), fps)))
        end_f = max(start_f + 1, min(total_frames, frame_index(float(scene["end_seconds"]), fps)))
        dur_f = max(1, min(total_frames - start_f, end_f - start_f))
        clip_id = f"clip-{scene['id']}"
        video_clips.append(
            {
                "id": clip_id,
                "clip_type": "source_coded",
                "label": scene.get("purpose", scene["id"])[:160],
                "scene_id": scene["id"],
                "start_frame": start_f,
                "duration_frames": dur_f,
                "source_in_frame": start_f,
                "source_out_frame": end_f,
                "volume": 1.0,
                "crop": None,
                "text_overlay": None,
                "source_ref": {
                    "kind": "agent_project" if agent_art else "generated_text",
                    "artifact_id": agent_art.id if agent_art else None,
                    "scene_id": scene["id"],
                    "sha256": agent_art.sha256 if agent_art else None,
                },
            }
        )
        if idx > 0:
            prev_id = video_clips[idx - 1]["id"]
            tr_kind = "crossfade" if "fade" in str(scene.get("transition") or "").lower() else "cut"
            tr_dur = min(12, dur_f // 3, video_clips[idx - 1]["duration_frames"] // 3) if tr_kind != "cut" else 0
            transitions.append(
                {
                    "id": f"tr-{idx}",
                    "from_clip_id": prev_id,
                    "to_clip_id": clip_id,
                    "kind": tr_kind,
                    "duration_frames": tr_dur,
                }
            )
        st = stage_arts.get(scene["id"])
        speech_durations.append(st.duration_seconds if st else None)
        if st:
            st_frames = max(1, min(dur_f, frame_index(float(st.duration_seconds or (dur_f / fps)), fps)))
            narration_clips.append(
                {
                    "id": f"nar-{scene['id']}",
                    "clip_type": "audio_stem",
                    "label": f"Narration {scene['id']}",
                    "scene_id": scene["id"],
                    "start_frame": start_f,
                    "duration_frames": st_frames,
                    "source_in_frame": 0,
                    "source_out_frame": st_frames,
                    "volume": 1.0,
                    "crop": None,
                    "text_overlay": None,
                    "source_ref": {
                        "kind": "stage_artifact",
                        "artifact_id": st.id,
                        "scene_id": scene["id"],
                        "sha256": st.sha256,
                    },
                }
            )

    raw_cues = caption_cues(scenes, speech_durations)
    cues = []
    for idx, (s_sec, e_sec, text) in enumerate(raw_cues):
        sf = max(0, min(total_frames - 1, frame_index(s_sec, fps)))
        ef = max(sf + 1, min(total_frames, frame_index(e_sec, fps)))
        matched_scene_id = next(
            (sc["id"] for sc in scenes if float(sc["start_seconds"]) <= s_sec + 1e-4 and s_sec < float(sc["end_seconds"]) + 1e-4),
            scenes[0]["id"] if scenes else None,
        )
        cues.append({"id": f"cue-{idx + 1}", "scene_id": matched_scene_id, "start_frame": sf, "end_frame": ef, "text": text})

    music_clips: list[dict[str, Any]] = []
    sfx_clips: list[dict[str, Any]] = []
    if render_cfg.get("music", "auto") != "off":
        music_clips.append({
            "id": "music-bed-1",
            "clip_type": "music",
            "label": "Background Music Bed",
            "scene_id": scenes[0]["id"] if scenes else None,
            "start_frame": 0,
            "duration_frames": total_frames,
            "source_in_frame": 0,
            "source_out_frame": total_frames,
            "volume": 0.45,
            "crop": None,
            "text_overlay": None,
            "source_ref": {"kind": "agent_project" if agent_art else "generated_text", "artifact_id": agent_art.id if agent_art else None, "sha256": agent_art.sha256 if agent_art else None},
        })
    for sc_idx, sc in enumerate(scenes):
        sfx_items = sc.get("sfx") or []
        if sfx_items:
            sf = max(0, min(total_frames - 1, frame_index(float(sc["start_seconds"]), fps)))
            ef = max(sf + 1, min(total_frames, frame_index(float(sc["end_seconds"]), fps)))
            dur_f = max(1, min(total_frames - sf, ef - sf))
            sfx_dur = max(1, min(dur_f, fps))
            sfx_clips.append({
                "id": f"sfx-{sc['id']}-{sc_idx + 1}",
                "clip_type": "sfx",
                "label": str(sfx_items[0])[:160],
                "scene_id": sc["id"],
                "start_frame": sf,
                "duration_frames": sfx_dur,
                "source_in_frame": 0,
                "source_out_frame": sfx_dur,
                "volume": 0.85,
                "crop": None,
                "text_overlay": None,
                "source_ref": {"kind": "agent_project" if agent_art else "generated_text", "artifact_id": agent_art.id if agent_art else None, "scene_id": sc["id"], "sha256": agent_art.sha256 if agent_art else None},
            })

    doc = {
        "schema_version": "1.0.0" if width < height else "1.1.0",
        "fps": fps,
        "width": width,
        "height": height,
        "total_frames": total_frames,
        "tracks": [
            {"id": "track-video", "kind": "video", "label": "Primary Video", "layer_order": 0, "muted": False, "clips": video_clips},
            {"id": "track-overlay", "kind": "overlay", "label": "Graphics & Overlays", "layer_order": 1, "muted": False, "clips": []},
            {"id": "track-narration", "kind": "narration", "label": "Narration", "layer_order": 2, "muted": False, "clips": narration_clips},
            {"id": "track-music", "kind": "music", "label": "Music", "layer_order": 3, "muted": False, "clips": music_clips},
            *([{"id": "track-sfx", "kind": "sfx", "label": "SFX", "layer_order": 4, "muted": False, "clips": sfx_clips}] if sfx_clips else []),
        ],
        "transitions": transitions,
        "captions": {
            "enabled": bool(render_cfg.get("caption", True)),
            "font_size": 34,
            "position": "bottom",
            "cues": cues,
        },
        "audio_mix": {
            "sample_rate": SAMPLE_RATE,
            "duck_music_during_speech": True,
            "loudnorm_lufs": -16.0,
            "narration_gain": 1.0,
            "music_gain": 0.45,
            "sfx_gain": 0.85,
            "clip_audio_gain": 0.9,
        },
        "dependencies": [],
        "render_plan": {
            "codec": "h264",
            "crf": int(render_cfg.get("crf") or 22),
            "preset": str((job.config or {}).get("generation", {}).get("preset") or "fast"),
            "burn_captions": False,
            "operations": ["normalize_video_clips", "apply_transitions", "mix_audio_48k", "encode_h264_aac"],
        },
    }
    doc["dependencies"] = build_dependency_graph(doc)
    return doc


def _render_text_badge_png(
    out_path: Path,
    *,
    width: int,
    height: int,
    text: str,
    position: str,
    font_size: int,
    color: str,
    background: str,
) -> None:
    img = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", font_size)
    except OSError:
        font = ImageFont.load_default()
    lines: list[str] = []
    words_list = text.split()
    curr = ""
    for w in words_list:
        cand = f"{curr} {w}".strip()
        bbox = draw.textbbox((0, 0), cand, font=font)
        if curr and (bbox[2] - bbox[0]) > width - 120:
            lines.append(curr)
            curr = w
        else:
            curr = cand
    if curr:
        lines.append(curr)
    block = "\n".join(lines) if lines else text
    tb = draw.multiline_textbbox((0, 0), block, font=font, spacing=8, align="center")
    tw = tb[2] - tb[0]
    th = tb[3] - tb[1]
    pad_x, pad_y = 26, 16
    box_w = tw + pad_x * 2
    box_h = th + pad_y * 2
    bx = (width - box_w) // 2
    by = int(height * 0.12) if position == "top" else (int(height * 0.5 - box_h / 2) if position == "center" else int(height * 0.78 - box_h))
    bg_rgba = (16, 24, 38, 210) if not background.startswith("#") else (
        int(background[1:3], 16), int(background[3:5], 16), int(background[5:7], 16), 215
    )
    fg_rgb = (255, 255, 255) if len(color) != 7 else (
        int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16), 255
    )
    draw.rounded_rectangle([bx, by, bx + box_w, by + box_h], radius=14, fill=bg_rgba)
    draw.multiline_text((bx + pad_x, by + pad_y), block, fill=fg_rgb, font=font, spacing=8, align="center")
    img.save(out_path, format="PNG")


def _extract_pcm_mono(src: Path, tmp_dir: Path, name: str) -> array:
    norm = tmp_dir / f"pcm_{name}.wav"
    res = run_local(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(src), "-ar", str(SAMPLE_RATE), "-ac", "1", "-f", "s16le", str(norm)],
        timeout=30,
    )
    if res.returncode or not norm.is_file():
        return array("h")
    raw = norm.read_bytes()
    arr = array("h")
    arr.frombytes(raw[: len(raw) - (len(raw) % 2)])
    return arr


def _render_source_archive_video(
    conf,
    session,
    artifact_id: str,
    *,
    width: int,
    height: int,
    fps: int,
    crf: int,
    preset: str,
    work_dir: Path,
    cache: dict[str, Path],
) -> Path:
    if artifact_id in cache:
        return cache[artifact_id]
    art = session.get(Artifact, artifact_id)
    if art is None:
        raise Error("NOT_FOUND", "Source project archive artifact not found.", 404)
    zip_path = artifact_path(conf, art.storage_key)
    if file_hash(zip_path) != art.sha256:
        raise Error("ARTIFACT_INVALID", "Timeline source no longer matches its version.", 409)
    entries = inspect_archive(zip_path.read_bytes())
    version = session.get(Version, art.version_id)
    if version and version.qa.get("engine") in {"manim", "remotion"}:
        from .media.sandbox_runner import rerender_authored_project

        if art.kind != "project" or "avs-motion.json" not in entries:
            raise Error("RUNTIME_LOCKED", "Missing the saved motion renderer profile.", 409)
        owner = session.get(Job, version.job_id)
        result = rerender_authored_project(zip_path, work_dir / f"motion_{artifact_id}",
                                           motion_cache=conf.data_dir / "motion-cache" / owner.workspace_id / owner.id,
                                           options={
            "width": width, "height": height, "fps": fps, "crf": crf, "preset": preset})
        if not result["qa"]["passed"] or result["qa"]["engine"] != version.qa["engine"]:
            raise Error("RENDER_FAILED", "Timeline source did not pass motion QA.", 422)
        cache[artifact_id] = result["files"]["video"]
        return cache[artifact_id]
    if not dynamic_renderer_status()["web_canvas_ready"]:
        raise Error("RUNTIME_NOT_READY", "Playwright Chromium and FFmpeg are required for source-coded timeline clips.", 503)
    src_dir = work_dir / f"src_{artifact_id[:8]}"
    extract_entries(entries, src_dir)
    spec = json.loads((src_dir / "video_spec.json").read_text("utf-8"))
    duration = float(spec["duration_target_seconds"])
    out_dir = work_dir / f"src_render_{artifact_id[:8]}"
    out_dir.mkdir(parents=True, exist_ok=True)
    rendered = _render_web_canvas(
        src_dir,
        {"runtime": {"engine": "web_canvas"}},
        {"width": width, "height": height, "fps": fps, "crf": crf, "preset": preset, "concurrency": 2},
        duration,
        None,
        out_dir,
    )
    cache[artifact_id] = rendered
    return rendered


def compile_and_render_timeline(
    conf,
    session,
    revision: TimelineRevision,
    *,
    workspace_id: str,
    actor_id: str,
) -> dict[str, Any]:
    """Deterministically compile a TimelineRevision into a validated MP4, thumbnail, and VTT captions."""
    doc = validate_timeline_document(session, workspace_id, revision.timeline_json)
    fps = int(doc["fps"])
    width = int(doc["width"])
    height = int(doc["height"])
    total_frames = int(doc["total_frames"])
    total_duration = total_frames / float(fps)
    render_plan = doc["render_plan"]
    crf = int(render_plan["crf"])
    preset = str(render_plan["preset"])
    ff_preset = ENCODER_PRESETS[preset]

    video_track = next((t for t in doc["tracks"] if t["kind"] == "video"), None)
    if not video_track or not video_track["clips"]:
        raise Error("INVALID_REQUEST", "Timeline requires at least one clip on the primary video track.", 422)
    ordered_clips = sorted(video_track["clips"], key=lambda c: c["start_frame"])
    transitions_by_pair = {(t["from_clip_id"], t["to_clip_id"]): t for t in doc.get("transitions", [])}

    with TemporaryDirectory(prefix="avs-tl-") as tmp:
        work_dir = Path(tmp)
        source_cache: dict[str, Path] = {}
        segment_paths: list[Path] = []
        clip_audio_segments: list[tuple[int, int, float, Path]] = []

        for idx, clip in enumerate(ordered_clips):
            seg_path = work_dir / f"seg_{idx:03d}.mp4"
            dur_frames = int(clip["duration_frames"])
            dur_sec = dur_frames / float(fps)
            in_sec = int(clip["source_in_frame"]) / float(fps)
            ctype = clip["clip_type"]
            ref = clip["source_ref"]

            if ctype == "source_coded":
                src_video = _render_source_archive_video(
                    conf,
                    session,
                    ref["artifact_id"],
                    width=width,
                    height=height,
                    fps=fps,
                    crf=crf,
                    preset=preset,
                    work_dir=work_dir,
                    cache=source_cache,
                )
                vf = f"scale={width}:{height}:flags=lanczos,fps={fps},format=yuv420p"
                res = run_local(
                    [
                        "ffmpeg", "-nostdin", "-v", "error", "-y",
                        "-ss", f"{in_sec:.6f}", "-i", str(src_video),
                        "-t", f"{dur_sec:.6f}", "-an", "-vf", vf,
                        "-c:v", "libx264", "-preset", ff_preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
                        str(seg_path),
                    ],
                    timeout=90,
                )
            elif ctype == "video_clip":
                asset = session.get(MediaAsset, ref["asset_id"])
                asset_file = artifact_path(conf, f"{workspace_id}/{asset.id}")
                crop_filter = ""
                if clip.get("crop"):
                    c = clip["crop"]
                    crop_filter = f"crop=iw*{c['width']}:ih*{c['height']}:iw*{c['x']}:ih*{c['y']},"
                vf = (
                    f"{crop_filter}scale={width}:{height}:force_original_aspect_ratio=increase,"
                    f"crop={width}:{height},fps={fps},format=yuv420p"
                )
                res = run_local(
                    [
                        "ffmpeg", "-nostdin", "-v", "error", "-y",
                        "-ss", f"{in_sec:.6f}", "-i", str(asset_file),
                        "-t", f"{dur_sec:.6f}", "-an", "-vf", vf,
                        "-c:v", "libx264", "-preset", ff_preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
                        str(seg_path),
                    ],
                    timeout=90,
                )
                if asset.details.get("has_audio") and float(clip.get("volume", 1.0)) > 0:
                    clip_audio = work_dir / f"clip_audio_{idx:03d}.wav"
                    ares = run_local(
                        [
                            "ffmpeg", "-nostdin", "-v", "error", "-y",
                            "-ss", f"{in_sec:.6f}", "-i", str(asset_file),
                            "-t", f"{dur_sec:.6f}", "-vn", "-ar", str(SAMPLE_RATE), "-ac", "1",
                            str(clip_audio),
                        ],
                        timeout=30,
                    )
                    if ares.returncode == 0 and clip_audio.is_file():
                        clip_audio_segments.append((clip["start_frame"], dur_frames, float(clip["volume"]), clip_audio))
            else:  # image
                asset = session.get(MediaAsset, ref["asset_id"])
                asset_file = artifact_path(conf, f"{workspace_id}/{asset.id}")
                vf = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},fps={fps},format=yuv420p"
                res = run_local(
                    [
                        "ffmpeg", "-nostdin", "-v", "error", "-y",
                        "-loop", "1", "-t", f"{dur_sec:.6f}", "-i", str(asset_file),
                        "-vf", vf, "-c:v", "libx264", "-preset", ff_preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
                        str(seg_path),
                    ],
                    timeout=60,
                )
            if res.returncode or not seg_path.is_file() or seg_path.stat().st_size < 256:
                raise Error("RENDER_FAILED", f"Failed to compile clip {clip['id']}: {res.stderr.decode(errors='replace')[-400:]}", 422)
            segment_paths.append(seg_path)

        # Stitch video segments with transitions (xfade or concat)
        composed_video = work_dir / "composed_video.mp4"
        if len(segment_paths) == 1:
            composed_video.write_bytes(segment_paths[0].read_bytes())
        else:
            xfade_map = {"crossfade": "fade", "fade_black": "fadeblack", "wipe_left": "wipeleft", "slide_up": "slideup"}
            # Build chained xfade filtergraph when transitions exist, otherwise fast concat.
            has_xfade = any(
                transitions_by_pair.get((ordered_clips[i]["id"], ordered_clips[i + 1]["id"]), {}).get("kind", "cut") != "cut"
                and transitions_by_pair.get((ordered_clips[i]["id"], ordered_clips[i + 1]["id"]), {}).get("duration_frames", 0) > 0
                for i in range(len(ordered_clips) - 1)
            )
            if not has_xfade:
                concat_list = work_dir / "concat.txt"
                concat_list.write_text("\n".join(f"file '{p.as_posix()}'" for p in segment_paths), encoding="utf-8")
                st_res = run_local(
                    [
                        "ffmpeg", "-nostdin", "-v", "error", "-y",
                        "-f", "concat", "-safe", "0", "-i", str(concat_list),
                        "-t", f"{total_duration:.6f}",
                        "-c:v", "libx264", "-preset", ff_preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
                        str(composed_video),
                    ],
                    timeout=90,
                )
            else:
                cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
                for p in segment_paths:
                    cmd.extend(["-i", str(p)])
                filters = []
                prev_label = "[0:v]"
                accum_dur = ordered_clips[0]["duration_frames"] / float(fps)
                for i in range(len(ordered_clips) - 1):
                    c_from = ordered_clips[i]
                    c_to = ordered_clips[i + 1]
                    tr = transitions_by_pair.get((c_from["id"], c_to["id"]), {"kind": "cut", "duration_frames": 0})
                    t_kind = tr["kind"]
                    t_frames = int(tr["duration_frames"])
                    if t_kind == "cut" or t_frames <= 0:
                        t_kind = "crossfade"
                        t_frames = 1
                    t_sec = t_frames / float(fps)
                    offset = max(0.0, accum_dur - t_sec)
                    out_label = f"[v{i + 1}]"
                    filters.append(
                        f"{prev_label}[{i + 1}:v]xfade=transition={xfade_map.get(t_kind, 'fade')}:duration={t_sec:.6f}:offset={offset:.6f}{out_label}"
                    )
                    prev_label = out_label
                    accum_dur = offset + (c_to["duration_frames"] / float(fps))
                # Pad/trim to exact total_duration so timeline contract holds
                filters.append(f"{prev_label}tpad=stop_mode=clone:stop_duration=2,trim=duration={total_duration:.6f},setpts=PTS-STARTPTS[vout]")
                cmd.extend([
                    "-filter_complex", ";".join(filters),
                    "-map", "[vout]",
                    "-c:v", "libx264", "-preset", ff_preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
                    str(composed_video),
                ])
                st_res = run_local(cmd, timeout=120)
            if st_res.returncode or not composed_video.is_file():
                raise Error("RENDER_FAILED", f"Timeline composition failed: {st_res.stderr.decode(errors='replace')[-500:]}", 422)

        # Apply overlay text graphics and optional burned-in captions via RGBA PNG overlays
        overlay_items: list[tuple[int, int, Path]] = []
        for track in doc["tracks"]:
            if track["kind"] == "overlay" and not track["muted"]:
                for idx, clip in enumerate(track["clips"]):
                    if clip["clip_type"] == "text_graphic" and clip.get("text_overlay"):
                        ov_png = work_dir / f"ov_{idx}_{clip['id']}.png"
                        to = clip["text_overlay"]
                        _render_text_badge_png(
                            ov_png,
                            width=width,
                            height=height,
                            text=to["text"],
                            position=to["position"],
                            font_size=int(to["font_size"]),
                            color=to["color"],
                            background=to["background"],
                        )
                        overlay_items.append((int(clip["start_frame"]), int(clip["start_frame"] + clip["duration_frames"] - 1), ov_png))

        if doc["captions"]["enabled"] and render_plan.get("burn_captions"):
            cap_cfg = doc["captions"]
            for idx, cue in enumerate(cap_cfg["cues"]):
                cap_png = work_dir / f"cap_{idx}.png"
                _render_text_badge_png(
                    cap_png,
                    width=width,
                    height=height,
                    text=cue["text"],
                    position=cap_cfg["position"],
                    font_size=int(cap_cfg["font_size"]),
                    color="#ffffff",
                    background="#101826",
                )
                overlay_items.append((int(cue["start_frame"]), int(cue["end_frame"] - 1), cap_png))

        visual_ready = composed_video
        if overlay_items:
            overlaid = work_dir / "overlaid.mp4"
            cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(composed_video)]
            for _, _, p in overlay_items:
                cmd.extend(["-i", str(p)])
            filters = []
            prev = "[0:v]"
            for idx, (sf, ef, _) in enumerate(overlay_items, start=1):
                out_lbl = "[vfin]" if idx == len(overlay_items) else f"[vo{idx}]"
                filters.append(f"{prev}[{idx}:v]overlay=0:0:enable='between(n,{sf},{ef})'{out_lbl}")
                prev = out_lbl
            cmd.extend([
                "-filter_complex", ";".join(filters),
                "-map", "[vfin]",
                "-c:v", "libx264", "-preset", ff_preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
                str(overlaid),
            ])
            ov_res = run_local(cmd, timeout=120)
            if ov_res.returncode or not overlaid.is_file():
                raise Error("RENDER_FAILED", f"Overlay compositing failed: {ov_res.stderr.decode(errors='replace')[-400:]}", 422)
            visual_ready = overlaid

        # Deterministic 48 kHz audio timeline mixing
        mix_cfg = doc["audio_mix"]
        total_samples = round(total_duration * SAMPLE_RATE)
        narration_bus = [0.0] * total_samples
        music_bus = [0.0] * total_samples
        sfx_bus = [0.0] * total_samples
        clip_bus = [0.0] * total_samples
        speech_active = [False] * total_samples
        has_any_audio = False

        for start_f, dur_f, vol, wav_p in clip_audio_segments:
            pcm = _extract_pcm_mono(wav_p, work_dir, wav_p.stem)
            if not pcm:
                continue
            has_any_audio = True
            start_sample = round((start_f / float(fps)) * SAMPLE_RATE)
            max_s = round((dur_f / float(fps)) * SAMPLE_RATE)
            for i in range(min(len(pcm), max_s)):
                pos = start_sample + i
                if pos >= total_samples:
                    break
                clip_bus[pos] += pcm[i] * vol * float(mix_cfg["clip_audio_gain"])

        for track in doc["tracks"]:
            if track["muted"] or track["kind"] not in {"narration", "music", "sfx"}:
                continue
            for clip in track["clips"]:
                ref = clip["source_ref"]
                src_path: Path | None = None
                if ref["kind"] == "stage_artifact" and ref.get("artifact_id"):
                    st = session.get(StageArtifact, ref["artifact_id"])
                    if st:
                        src_path = artifact_path(conf, f"{workspace_id}/{st.id}")
                elif ref["kind"] == "media_asset" and ref.get("asset_id"):
                    ma = session.get(MediaAsset, ref["asset_id"])
                    if ma:
                        src_path = artifact_path(conf, f"{workspace_id}/{ma.id}")
                if not src_path or not src_path.is_file():
                    continue
                pcm = _extract_pcm_mono(src_path, work_dir, clip["id"])
                if not pcm:
                    continue
                has_any_audio = True
                start_sample = round((clip["start_frame"] / float(fps)) * SAMPLE_RATE)
                in_sample = round((clip["source_in_frame"] / float(fps)) * SAMPLE_RATE)
                dur_samples = round((clip["duration_frames"] / float(fps)) * SAMPLE_RATE)
                gain = float(clip["volume"]) * float(
                    mix_cfg["narration_gain"] if track["kind"] == "narration" else (
                        mix_cfg["music_gain"] if track["kind"] == "music" else mix_cfg["sfx_gain"]
                    )
                )
                target_bus = narration_bus if track["kind"] == "narration" else (music_bus if track["kind"] == "music" else sfx_bus)
                for i in range(dur_samples):
                    src_i = in_sample + i
                    pos = start_sample + i
                    if src_i >= len(pcm) or pos >= total_samples:
                        break
                    val = pcm[src_i] * gain
                    target_bus[pos] += val
                    if track["kind"] == "narration" and abs(val) > 80:
                        speech_active[pos] = True

        final_audio: Path | None = None
        if has_any_audio:
            raw_mix = work_dir / "mix_raw.wav"
            duck = bool(mix_cfg["duck_music_during_speech"])
            duck_gain = 1.0
            with wave.open(str(raw_mix), "wb") as wf:
                wf.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
                chunk = array("h")
                for idx in range(total_samples):
                    if duck:
                        target_d = 0.35 if speech_active[idx] else 1.0
                        duck_gain += (target_d - duck_gain) * 0.002
                    total_val = narration_bus[idx] + clip_bus[idx] + (music_bus[idx] * duck_gain) + sfx_bus[idx]
                    chunk.append(max(-32767, min(32767, round(total_val))))
                    if len(chunk) >= 16384:
                        wf.writeframesraw(chunk.tobytes())
                        chunk = array("h")
                if chunk:
                    wf.writeframesraw(chunk.tobytes())
            final_audio = work_dir / "mix_norm.wav"
            lufs = float(mix_cfg["loudnorm_lufs"])
            nres = run_local(
                [
                    "ffmpeg", "-nostdin", "-v", "error", "-y",
                    "-i", str(raw_mix),
                    "-af", f"loudnorm=I={lufs}:TP=-1.5:LRA=8",
                    "-t", f"{total_duration:.6f}",
                    "-ar", str(SAMPLE_RATE), "-ac", "1",
                    str(final_audio),
                ],
                timeout=30,
            )
            if nres.returncode or not final_audio.is_file():
                raise Error("RENDER_FAILED", "Timeline audio normalization failed.", 422)

        final_mp4 = work_dir / "video.mp4"
        mux_cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(visual_ready)]
        if final_audio is not None:
            mux_cmd.extend(["-i", str(final_audio), "-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "160k"])
        else:
            mux_cmd.extend(["-an"])
        mux_cmd.extend([
            "-c:v", "copy" if not overlay_items else "libx264",
            "-t", f"{total_duration:.6f}",
            "-movflags", "+faststart",
            str(final_mp4),
        ])
        mres = run_local(mux_cmd, timeout=90)
        if mres.returncode or not final_mp4.is_file():
            raise Error("RENDER_FAILED", "Final timeline MP4 mux failed.", 422)

        from .demo_evidence import cleared_recordings
        from .media.program_assembly import composite_recordings

        evidence_pairs = []
        if revision.job_id:
            records = cleared_recordings(session, conf, workspace_id, revision.job_id)
            final_mp4, evidence_pairs = composite_recordings(final_mp4, records)

        thumb_path = work_dir / "thumbnail.jpg"
        run_local(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(final_mp4), "-ss", f"{min(0.5, total_duration / 2):.3f}", "-vframes", "1", str(thumb_path)],
            timeout=20,
        )

        # Write VTT captions
        vtt_lines = ["WEBVTT", ""]
        for cue in doc["captions"]["cues"]:
            s_sec = cue["start_frame"] / float(fps)
            e_sec = cue["end_frame"] / float(fps)
            vtt_lines.append(f"{vtt_time(s_sec)} --> {vtt_time(e_sec)}")
            vtt_lines.append(cue["text"].replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
            vtt_lines.append("")
        vtt_path = work_dir / "captions.vtt"
        vtt_path.write_text("\n".join(vtt_lines), encoding="utf-8")

        qa = validate_video(
            final_mp4,
            {
                "width": width,
                "height": height,
                "fps": fps,
                "codec": "h264",
                "narration": bool(any(t["clips"] for t in doc["tracks"] if t["kind"] == "narration" and not t["muted"])),
                "music": "auto" if has_any_audio else "off",
            },
            total_duration,
            speech_expected=bool(any(t["clips"] for t in doc["tracks"] if t["kind"] == "narration" and not t["muted"])),
        )
        qa["timeline_revision_id"] = revision.id
        qa["timeline_version_number"] = revision.version_number
        qa["creative_qa"] = evaluate_creative_qa(technical_qa=qa, timeline=doc)
        if not qa["passed"]:
            revision.status = "failed"
            revision.result_metadata = {"qa": qa}
            raise Error("QA_FAILED", f"Compiled timeline failed QA: {'; '.join(qa['errors'])}", 422)

        video_key = f"{workspace_id}/{uid()}"
        v_sha, v_size = store_file(conf, video_key, final_mp4)
        vtt_key = f"{workspace_id}/{uid()}"
        c_sha, c_size = store_file(conf, vtt_key, vtt_path)
        thumb_key = f"{workspace_id}/{uid()}" if thumb_path.is_file() else None
        if thumb_key:
            t_sha, t_size = store_file(conf, thumb_key, thumb_path)
        else:
            t_sha, t_size = None, 0

        # If linked to a Job, materialize an immutable Version + Artifacts and revoke stale approvals.
        if revision.job_id:
            job = lock_row(session, Job, revision.job_id)
            if job is not None:
                if job.active_version_id:
                    from .cuts import flag_descendants_for_review

                    flag_descendants_for_review(session, workspace_id, job.active_version_id)
                revoke_reviews(session, job)
                v_num = (
                    session.scalar(select(func.coalesce(func.max(Version.number), 0)).where(Version.job_id == job.id)) + 1
                )
                ver = Version(
                    job_id=job.id,
                    number=v_num,
                    sha256=v_sha,
                    spec=job.spec or {"title": revision.edit_instruction or "Hybrid timeline edit", "scenes": []},
                    research=job.research or {"sources": []},
                    qa=qa,
                    metadata_={
                        "title": (job.spec or {}).get("publishing", {}).get("suggested_title", job.topic or "Edited video")[:100],
                        "caption": (job.spec or {}).get("publishing", {}).get("suggested_caption", "")[:2200],
                        "privacy": "private",
                        "account_ids": (job.config or {}).get("stage3", {}).get("destination_account_ids", []),
                    },
                    provenance={
                        "timeline_revision_id": revision.id,
                        "timeline_version_number": revision.version_number,
                        "timeline_sha256": revision.sha256,
                        "edit_instruction": revision.edit_instruction,
                        "render_mode": "hybrid_timeline",
                        "evidence_pairs": evidence_pairs,
                    },
                )
                session.add(ver)
                session.flush()
                for kind, skey, sha, sz, mime, fname in [
                    ("video", video_key, v_sha, v_size, "video/mp4", "video.mp4"),
                    ("captions", vtt_key, c_sha, c_size, "text/vtt", "captions.vtt"),
                    *([("thumbnail", thumb_key, t_sha, t_size, "image/jpeg", "thumbnail.jpg")] if thumb_key else []),
                ]:
                    art_id = uid()
                    art_key = f"{workspace_id}/{art_id}"
                    store_file(conf, art_key, artifact_path(conf, skey))
                    session.add(
                        Artifact(
                            id=art_id,
                            version_id=ver.id,
                            kind=kind,
                            storage_key=art_key,
                            sha256=sha,
                            size=sz,
                            mime=mime,
                            filename=fname,
                        )
                    )
                from .delivery import queue_delivery_materialization, revoke_variant_approvals

                session.flush()
                revoke_variant_approvals(session, job_id=job.id)
                queue_delivery_materialization(session, job, ver)
                job.active_version_id = ver.id
                if job.status in {"approved", "rejected"}:
                    job.status = "awaiting_review"
                job.updated_at = now()
                revision.rendered_version_id = ver.id

        revision.status = "rendered"
        revision.result_metadata = {
            "video_storage_key": video_key,
            "video_sha256": v_sha,
            "video_bytes": v_size,
            "captions_storage_key": vtt_key,
            "thumbnail_storage_key": thumb_key,
            "qa": qa,
        }
        audit(session, workspace_id, actor_id, "timeline.rendered", revision.id, sha256=v_sha)
        return revision.result_metadata
