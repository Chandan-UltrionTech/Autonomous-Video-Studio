from __future__ import annotations

import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from studio.media import (
    STYLE_IDS,
    render_video,
    renderer_status,
    rerender_project,
    validate_video,
)
from studio.media.composition import validate_plan, validate_timeline


def video_spec(style: str = "motion_graphics") -> dict:
    return {
        "schema_version": "1.0.0",
        "job_id": "renderer-test",
        "title": "Signals in the night",
        "topic": "Signals in the night",
        "language": "en-US",
        "genre": "educational",
        "style_id": style,
        "format": {"width": 320, "height": 568, "fps": 12},
        "duration_target_seconds": 4,
        "hook": "What makes a signal travel?",
        "story_beats": ["Question", "Demonstration"],
        "scenes": [
            {
                "id": "opening",
                "start_seconds": 0,
                "end_seconds": 2,
                "purpose": "Opening",
                "visual_direction": "A moving orbit",
                "narration": "Follow this signal.",
                "camera": "Wide",
                "animation": "Orbit",
                "transition": "Cut",
                "sfx": [],
                "music_cue": "",
                "caption_text": "Follow this signal.",
                "source_claim_ids": [],
            },
            {
                "id": "payoff",
                "start_seconds": 2,
                "end_seconds": 4,
                "purpose": "Notice the repeating pulse",
                "visual_direction": "A moving network diagram",
                "narration": "Notice how it repeats.",
                "camera": "Wide",
                "animation": "Network",
                "transition": "Cut",
                "sfx": [],
                "music_cue": "",
                "caption_text": "Notice how it repeats.",
                "source_claim_ids": [],
            },
        ],
        "source_claims": [],
        "audio_plan": {"voice_id": "system", "music_rights_profile": "none"},
        "publishing": {
            "requires_human_approval": True,
            "suggested_title": "Signals",
            "suggested_caption": "",
        },
    }


def test_invalid_timeline_and_remote_plan_fail_closed() -> None:
    spec = video_spec()
    spec["scenes"][1]["start_seconds"] = 1.9
    with pytest.raises(ValueError, match="contiguous"):
        validate_timeline(spec, 12)
    plan = validate_plan(spec, None)
    plan["scenes"][1]["scene_id"] = "opening"
    with pytest.raises(ValueError, match="scene IDs"):
        validate_plan(spec, plan)
    plan["scenes"][0]["file"] = "../../secret"
    with pytest.raises(ValueError, match="composition fields"):
        validate_plan(spec, plan)


@pytest.mark.parametrize("style", STYLE_IDS)
def test_render_template_and_apply_controls(tmp_path: Path, style: str) -> None:
    if not renderer_status()["ready"]:
        pytest.skip("FFmpeg with libx264 and AAC is needed for media integration")
    event_frames = []
    options = {
        "narration": False,
        "fps": 15,
        "width": 360,
        "height": 640,
        "concurrency": 1,
        "crf": 24,
        "preset": "fast",
        "caption": style != "doodle",
    }
    result = render_video(
        video_spec(style),
        tmp_path / "output",
        options=options,
        on_progress=lambda current, total: event_frames.append((current, total)),
    )
    assert result["qa"]["passed"], result["qa"]
    assert result["qa"]["analysis"]["full_decode"]
    assert result["manifest"]["frame_count"] == 60
    assert event_frames == [(0, 60), (15, 60), (30, 60), (45, 60), (60, 60)]
    assert all(
        result["manifest"]["settings"][key] == value for key, value in options.items()
    )
    with zipfile.ZipFile(result["files"]["project"]) as archive:
        assert {
            "project.json",
            "requirements.txt",
            "media/__init__.py",
            "asset_rights.json",
        } <= set(archive.namelist())
    caption_text = result["files"]["captions"].read_text(encoding="utf-8")
    assert ("Follow this signal." in caption_text) == options["caption"]
    with pytest.raises(FileExistsError):
        render_video(video_spec(style), tmp_path / "output", options=options)


def test_actual_audio_and_deterministic_rerender(tmp_path: Path) -> None:
    capabilities = renderer_status()
    if not capabilities["ready"] or not capabilities["voice_engine"]:
        pytest.skip(
            "FFmpeg and supported narration engine are needed for audio integration"
        )
    initial = render_video(video_spec("mascot"), tmp_path / "first")
    assert initial["qa"]["passed"], initial["qa"]
    assert initial["qa"]["analysis"]["max_volume_dbfs"] > -35
    rerender = rerender_project(initial["files"]["project"], tmp_path / "rerender")
    assert rerender["qa"]["passed"], rerender["qa"]
    assert (
        initial["manifest"]["files"]["video"]["sha256"]
        == rerender["manifest"]["files"]["video"]["sha256"]
    )


def test_authored_music_and_timed_cues_are_real_audio(tmp_path: Path) -> None:
    if not renderer_status()["ready"]:
        pytest.skip("FFmpeg with libx264 and AAC is needed for audio integration")
    model = video_spec()
    model["scenes"][0]["sfx"] = ["chime@0.5", "../../untrusted.wav"]
    rendered = render_video(
        model, tmp_path / "effects", options={"narration": False, "music": "original"}
    )
    assert rendered["qa"]["passed"], rendered["qa"]
    assert rendered["qa"]["analysis"]["max_volume_dbfs"] > -35
    assert rendered["manifest"]["audio"]["sound_effects"] == 1
    assert "Omitted 1 unsupported" in rendered["qa"]["warnings"][0]


def test_corrupt_black_and_silent_media_are_rejected(tmp_path: Path) -> None:
    settings = {
        "width": 320,
        "height": 568,
        "fps": 12,
        "codec": "h264",
        "narration": True,
        "music": "off",
    }
    if not renderer_status()["ready"]:
        pytest.skip("FFmpeg with libx264 and AAC is needed for media integration")
    for color in ("black", "red"):
        file = tmp_path / f"{color}.mp4"
        subprocess.run(
            [
                shutil.which("ffmpeg"),
                "-nostdin",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"color={color}:s=320x568:r=12",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=48000:cl=mono",
                "-t",
                "2",
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
                "-pix_fmt",
                "yuv420p",
                str(file),
            ],
            check=True,
        )
        qa = validate_video(file, settings, 2, speech_expected=True)
        assert not qa["passed"]
        assert "Expected narration is missing or inaudible." in qa["errors"]
        assert ("Video contains a prolonged black interval." in qa["errors"]) == (
            color == "black"
        )
    corrupt = tmp_path / "corrupt.mp4"
    corrupt.write_bytes(b"invalid mp4" * 6)
    assert (
        "FFprobe could not read the MP4."
        in validate_video(corrupt, settings, 2)["errors"]
    )
