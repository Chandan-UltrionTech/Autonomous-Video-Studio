"""Tests for the Canonical Hybrid Video Timeline compiler, mixed-source MP4 render, and asset rights."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from studio.api import create_app
from studio.config import Config
from studio.db import Artifact, Job, MediaAsset, StageArtifact, Version, bootstrap, create_schema, db
from studio.media.sandbox_runner import dynamic_renderer_status
from studio.storage import store_file

from tests.test_e2e_workflow import _firefly_project, _zip_bytes


def _sample_clip(tmp_path: Path) -> Path:
    out = tmp_path / "clip.mp4"
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y",
            "-f", "lavfi", "-i", "color=c=#2a6f97:s=720x1280:r=24:d=4.0",
            "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=4.0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            str(out),
        ],
        check=True,
    )
    return out


def _sample_wav(tmp_path: Path) -> Path:
    out = tmp_path / "narration.wav"
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y",
            "-f", "lavfi", "-i", "sine=frequency=520:sample_rate=48000:duration=2.5",
            "-ar", "48000", "-ac", "1", "-sample_fmt", "s16",
            str(out),
        ],
        check=True,
    )
    return out


def test_hybrid_timeline_compiles_source_coded_plus_video_clip_transition_narration_and_overlay(tmp_path, monkeypatch):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Playwright + FFmpeg required for source-coded clip render")
    monkeypatch.setenv("STUDIO_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
    monkeypatch.setenv("STUDIO_ENCRYPTION_KEY", "a" * 32)

    conf = Config()
    create_schema(conf)
    bootstrap(conf, "Studio", "admin@studio.local", "correct-horse-battery-staple")
    app = create_app(conf)
    client = TestClient(app, base_url="http://127.0.0.1:5173")
    login = client.post(
        "/api/v1/auth/login",
        headers={"x-studio-request": "1"},
        json={"email": "admin@studio.local", "password": "correct-horse-battery-staple", "workspace": "studio"},
    ).json()["data"]

    proj = client.post(
        "/api/v1/projects",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
        json={"schema_version": "1.0.0", "name": "Hybrid Timeline Project"},
    ).json()["data"]

    clip_path = _sample_clip(tmp_path)
    wav_path = _sample_wav(tmp_path)
    files = _firefly_project()
    files["video_spec.json"] = json.dumps(
        {
            "schema_version": "1.0.0",
            "job_id": uuid4().hex,
            "duration_target_seconds": 6,
            "scenes": [{"id": "scene-1", "start_seconds": 0, "end_seconds": 6}],
        }
    ).encode("utf-8")
    zip_bytes = _zip_bytes(files)
    zip_file = tmp_path / "agent_project.zip"
    zip_file.write_bytes(zip_bytes)

    with db(conf, write=True) as session:
        job = Job(
            workspace_id=login["workspace_id"],
            project_id=proj["id"],
            user_id=login["id"],
            idempotency_key=uuid4().hex,
            request_hash="a" * 64,
            topic="Hybrid firefly showcase",
            status="awaiting_review",
            config={"entry_mode": "manual", "generation": {"preset": "fast", "max_cost": 5.0}},
            applied={"render": {"width": 720, "height": 1280, "fps": 24, "crf": 24}},
            spec={"title": "Hybrid Showcase", "scenes": [], "publishing": {"suggested_title": "Hybrid Showcase", "suggested_caption": "Hybrid"}},
            research={"sources": []},
        )
        session.add(job)
        session.flush()
        ver = Version(
            job_id=job.id,
            number=1,
            sha256="b" * 64,
            spec=job.spec,
            research=job.research,
            qa={"passed": True},
            metadata_={"title": "Hybrid Showcase"},
            provenance={},
        )
        session.add(ver)
        session.flush()
        art_id = str(uuid4())
        art_key = f"{login['workspace_id']}/{art_id}"
        sha, sz = store_file(conf, art_key, zip_file)
        session.add(
            Artifact(
                id=art_id,
                version_id=ver.id,
                kind="agent_project",
                storage_key=art_key,
                sha256=sha,
                size=sz,
                mime="application/zip",
                filename="agent_project.zip",
            )
        )
        nar_id = str(uuid4())
        nar_key = f"{login['workspace_id']}/{nar_id}"
        n_sha, n_sz = store_file(conf, nar_key, wav_path)
        session.add(
            StageArtifact(
                id=nar_id,
                job_id=job.id,
                attempt_ref=str(uuid4()),
                scene_id="scene-1",
                sha256=n_sha,
                size=n_sz,
                duration_seconds=2.5,
                sample_rate=48000,
                channels=1,
                codec="pcm_s16le",
            )
        )
        clip_id = str(uuid4())
        c_sha, c_sz = store_file(conf, f"{login['workspace_id']}/{clip_id}", clip_path)
        session.add(
            MediaAsset(
                id=clip_id,
                project_id=proj["id"],
                user_id=login["id"],
                label="Authorized B-roll clip",
                source_type="generated",
                role="source",
                rights="authorized_reuse",
                source_sha256=c_sha,
                sha256=c_sha,
                size=c_sz,
                mime="video/mp4",
                details={"original_format": "MP4", "duration_seconds": 4.0, "width": 720, "height": 1280, "fps": 24, "has_audio": True},
            )
        )
        insp_id = str(uuid4())
        i_sha = hashlib.sha256(b"insp").hexdigest()
        session.add(
            MediaAsset(
                id=insp_id,
                project_id=proj["id"],
                user_id=login["id"],
                label="Inspiration-only clip",
                source_type="upload",
                role="visual",
                rights="inspiration_only",
                source_sha256=i_sha,
                sha256=i_sha,
                size=100,
                mime="video/mp4",
                details={"original_format": "MP4"},
            )
        )
        job.active_version_id = ver.id

    # Verify inspiration_only asset cannot be placed on timeline
    bad_tl = {
        "schema_version": "1.0.0",
        "fps": 24,
        "width": 720,
        "height": 1280,
        "total_frames": 72,
        "tracks": [
            {
                "id": "v",
                "kind": "video",
                "label": "Video",
                "layer_order": 0,
                "muted": False,
                "clips": [
                    {
                        "id": "bad",
                        "clip_type": "video_clip",
                        "start_frame": 0,
                        "duration_frames": 72,
                        "source_in_frame": 0,
                        "source_out_frame": 72,
                        "volume": 1.0,
                        "source_ref": {"kind": "media_asset", "asset_id": insp_id},
                    }
                ],
            }
        ],
        "transitions": [],
        "captions": {"enabled": False, "font_size": 32, "position": "bottom", "cues": []},
        "audio_mix": {"sample_rate": 48000, "duck_music_during_speech": True, "loudnorm_lufs": -16.0, "narration_gain": 1.0, "music_gain": 0.4, "sfx_gain": 0.8, "clip_audio_gain": 0.9},
        "dependencies": [],
        "render_plan": {"codec": "h264", "crf": 24, "preset": "fast", "burn_captions": False, "operations": ["normalize"]},
    }
    rejected = client.post(
        "/api/v1/timelines",
        headers={"x-studio-request": "1"},
        json={"project_id": proj["id"], "timeline": bad_tl},
    )
    assert rejected.status_code == 422

    # Valid hybrid timeline: 72 frames (3s) source-coded + 72 frames (3s) video_clip with 12-frame crossfade -> 132 frames (5.5s)
    good_tl = {
        "schema_version": "1.0.0",
        "fps": 24,
        "width": 720,
        "height": 1280,
        "total_frames": 132,
        "tracks": [
            {
                "id": "v",
                "kind": "video",
                "label": "Primary Video",
                "layer_order": 0,
                "muted": False,
                "clips": [
                    {
                        "id": "c1",
                        "clip_type": "source_coded",
                        "scene_id": "scene-1",
                        "start_frame": 0,
                        "duration_frames": 72,
                        "source_in_frame": 0,
                        "source_out_frame": 72,
                        "volume": 1.0,
                        "source_ref": {"kind": "agent_project", "artifact_id": art_id, "scene_id": "scene-1"},
                    },
                    {
                        "id": "c2",
                        "clip_type": "video_clip",
                        "start_frame": 60,
                        "duration_frames": 72,
                        "source_in_frame": 0,
                        "source_out_frame": 72,
                        "volume": 0.7,
                        "source_ref": {"kind": "media_asset", "asset_id": clip_id},
                    },
                ],
            },
            {
                "id": "ov",
                "kind": "overlay",
                "label": "Titles",
                "layer_order": 1,
                "muted": False,
                "clips": [
                    {
                        "id": "title-1",
                        "clip_type": "text_graphic",
                        "start_frame": 12,
                        "duration_frames": 48,
                        "source_in_frame": 0,
                        "source_out_frame": 48,
                        "volume": 0.0,
                        "text_overlay": {"text": "Hybrid Scene Title", "position": "top", "font_size": 36, "color": "#ffffff", "background": "#101826"},
                        "source_ref": {"kind": "generated_text"},
                    }
                ],
            },
            {
                "id": "nar",
                "kind": "narration",
                "label": "Narration",
                "layer_order": 2,
                "muted": False,
                "clips": [
                    {
                        "id": "n1",
                        "clip_type": "audio_stem",
                        "scene_id": "scene-1",
                        "start_frame": 0,
                        "duration_frames": 60,
                        "source_in_frame": 0,
                        "source_out_frame": 60,
                        "volume": 1.0,
                        "source_ref": {"kind": "stage_artifact", "artifact_id": nar_id, "scene_id": "scene-1"},
                    }
                ],
            },
        ],
        "transitions": [{"id": "t1", "from_clip_id": "c1", "to_clip_id": "c2", "kind": "crossfade", "duration_frames": 12}],
        "captions": {
            "enabled": True,
            "font_size": 34,
            "position": "bottom",
            "cues": [{"id": "q1", "scene_id": "scene-1", "start_frame": 0, "end_frame": 60, "text": "Source-coded firefly meets video clip."}],
        },
        "audio_mix": {"sample_rate": 48000, "duck_music_during_speech": True, "loudnorm_lufs": -16.0, "narration_gain": 1.0, "music_gain": 0.45, "sfx_gain": 0.85, "clip_audio_gain": 0.8},
        "dependencies": [],
        "render_plan": {"codec": "h264", "crf": 24, "preset": "fast", "burn_captions": True, "operations": ["normalize", "xfade", "overlay", "mix_audio"]},
    }
    created = client.post(
        "/api/v1/timelines",
        headers={"x-studio-request": "1"},
        json={"project_id": proj["id"], "job_id": job.id, "timeline": good_tl, "edit_instruction": "Initial hybrid timeline"},
    )
    assert created.status_code == 201, created.text
    rev_id = created.json()["data"]["id"]

    rendered = client.post(f"/api/v1/timelines/{rev_id}/render", headers={"x-studio-request": "1"})
    assert rendered.status_code == 200, rendered.text
    rdata = rendered.json()["data"]
    assert rdata["status"] == "rendered"
    assert rdata["result_metadata"]["qa"]["passed"] is True
    assert rdata["rendered_version_id"]
    thumbnail = client.get(rdata["thumbnail_url"])
    assert thumbnail.status_code == 200
    assert thumbnail.headers["content-type"] == "image/jpeg"
    assert thumbnail.content.startswith(b"\xff\xd8")

    video_resp = client.get(rdata["video_url"])
    assert video_resp.status_code == 200
    assert video_resp.headers["content-type"] == "video/mp4"
    out_mp4 = tmp_path / "verified_hybrid.mp4"
    out_mp4.write_bytes(video_resp.content)

    # Probe and full decode the served MP4 independently
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-print_format", "json", str(out_mp4)],
        capture_output=True, text=True, check=True,
    )
    info = json.loads(probe.stdout)
    assert abs(float(info["format"]["duration"]) - 5.5) < 0.15
    assert {s["codec_type"] for s in info["streams"]} == {"video", "audio"}
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(out_mp4), "-f", "null", "-"], check=True)
