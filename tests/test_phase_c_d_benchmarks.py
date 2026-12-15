"""Phase C & D verification: full-length benchmarks (45-60s @ 30fps), audio/caption QA, scene provenance, review scorecard."""

from __future__ import annotations

import hashlib
import io
import json
import math
import struct
import wave
import zipfile
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select
from studio.api import create_app
from studio.benchmark import BENCHMARK_CASES, summarize_benchmark_run
from studio.config import Config
from studio.contracts import canonical, digest
from studio.creative_qa import build_scene_provenance, evaluate_creative_qa
from studio.db import Job, User, Version, Workspace, bootstrap, create_schema, db
from studio.media.audio_qa import validate_narration_inventory
from studio.media.qa import validate_variant_against_profile, validate_video
from studio.media.sandbox_runner import dynamic_renderer_status, render_authored_project
from studio.media.tts_broker import synthesize_narration_stems
from studio.platform_profiles import BUILTIN_PLATFORM_PROFILES
from studio.providers.speech_base import SpeechSynthesisResult
from studio.storage import file_hash


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path, content in files.items():
            zf.writestr(path, content)
    return buf.getvalue()


def _write_toned_wav(dest: Path, *, duration_s: float = 4.0, freq: float = 280.0, text: str = "Narration.") -> SpeechSynthesisResult:
    dest.parent.mkdir(parents=True, exist_ok=True)
    rate = 24_000
    nframes = max(1, int(duration_s * rate))
    buf = bytearray()
    for i in range(nframes):
        env = min(1.0, i / 1200.0, (nframes - i) / 1200.0)
        sample = int(9500 * env * math.sin(2 * math.pi * freq * (i / rate)))
        buf.extend(struct.pack("<h", sample))
    with wave.open(str(dest), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(bytes(buf))
    return SpeechSynthesisResult(
        audio_path=dest,
        provider_id="local_system",
        model_id="system",
        voice_id="system-female",
        duration_seconds=duration_s,
        sample_rate=rate,
        channels=1,
        codec="pcm_s16le",
        origin="local_system:system",
        license_note="Fixture deterministic speech audio.",
        transcript=text,
        word_timings=[],
        timing_source="interpolated",
        usage={"characters": len(text)},
        cost_usd=0.0,
        cost_basis="official_rate",
    )


def _profile(platform: str, surface: str) -> dict:
    return next(p for p in BUILTIN_PLATFORM_PROFILES if p["platform"] == platform and p["surface"] == surface)


def _run_authored_benchmark(
    tmp_path: Path,
    *,
    case_id: str,
    style_id: str,
    topic: str,
    title: str,
    duration_seconds: int,
    width: int,
    height: int,
    fps: int,
    scenes: list[dict],
    canvas_js: bytes,
    target_profile: tuple[str, str],
) -> tuple[dict, dict, list[dict]]:
    jid_uuid = str(uuid4())
    spec = {
        "schema_version": "1.0.0",
        "job_id": jid_uuid,
        "topic": topic,
        "title": title,
        "genre": "educational" if style_id != "animated_documentary" else "documentary",
        "style_id": style_id,
        "language": "en",
        "duration_target_seconds": duration_seconds,
        "format": {"width": width, "height": height, "fps": fps},
        "hook": scenes[0]["narration"],
        "story_beats": [s["purpose"] for s in scenes],
        "scenes": scenes,
        "source_claims": [
            {"id": "c1", "claim": f"Verified source backing {topic}.", "source_urls": ["https://doi.org/10.1000/bench"], "confidence": 0.95}
        ],
        "audio_plan": {"voice_id": "system", "music_rights_profile": "original"},
        "publishing": {"requires_human_approval": True, "suggested_title": title, "suggested_caption": topic},
    }
    research = {
        "topic": topic,
        "sources": [{"url": "https://doi.org/10.1000/bench", "publisher": "Science Archive", "title": topic, "excerpt": topic}],
    }

    class LocalTonedSpeech:
        def synthesize(self, text, direction, dest):
            return _write_toned_wav(dest, duration_s=7.5, freq=260.0 + (len(text) % 90), text=text)

    stems_dir = tmp_path / case_id / "stems"
    inventory = synthesize_narration_stems(
        spec,
        stems_dir,
        narration_enabled=True,
        requested_voice_id="system",
        speech_provider=LocalTonedSpeech(),
        attempt=1,
    )
    assert len(inventory["assets"]) == len(scenes)
    inv_qa = validate_narration_inventory(inventory, spec, stems_dir)
    assert inv_qa["passed"] is True, inv_qa["errors"]

    html = (
        f"<!doctype html><html><body style='margin:0;background:#0f172a'>"
        f"<canvas id='c' width='{width}' height='{height}'></canvas>"
        f"<script type='module' src='./src/main.js'></script></body></html>"
    ).encode("utf-8")
    files = {"index.html": html, "src/main.js": canvas_js}
    zip_data = _zip_bytes(files)
    manifest = {
        "schema_version": "2.0.0",
        "job_id": spec["job_id"],
        "attempt_id": str(uuid4()),
        "video_spec_sha256": hashlib.sha256(canonical(spec)).hexdigest(),
        "director_brief_sha256": hashlib.sha256(topic.encode("utf-8")).hexdigest(),
        "provider_id": "openai_agents",
        "provider_model_id": "gpt-6-sol",
        "remote_session_id": f"sess_bench_{case_id}",
        "runtime": {
            "engine": "web_canvas",
            "version": "1.0.0",
            "render_command": "avs-web-render --entry index.html",
            "working_directory": ".",
            "output": "video.mp4",
        },
        "generated_source_files": [
            {"path": k, "sha256": hashlib.sha256(v).hexdigest(), "purpose": "scene animation"}
            for k, v in files.items()
        ],
        "assets": [
            {k: a[k] for k in ("path", "sha256", "kind", "license", "origin")}
            for a in inventory["assets"]
        ],
        "requested_settings": {"width": width, "height": height, "fps": fps},
        "applied_settings": {"width": width, "height": height, "fps": fps},
        "render_mode": "hybrid",
        "status": "project_ready",
        "rendered_mp4_sha256": None,
        "source_artifact_sha256": hashlib.sha256(zip_data).hexdigest(),
    }

    out_dir = tmp_path / case_id / "render"
    rendered = render_authored_project(
        spec,
        json.dumps(manifest).encode("utf-8"),
        zip_data,
        out_dir,
        options={"width": width, "height": height, "fps": fps, "crf": 23, "preset": "fast", "concurrency": 4, "narration": True, "caption": True, "music": "auto"},
        asset_inventory=inventory,
        stems_dir=stems_dir / "assets" / "audio",
    )
    video_file = rendered["files"]["video"]
    tech_qa = validate_video(
        video_file,
        {"width": width, "height": height, "fps": fps, "codec": "h264", "narration": True, "music": "auto"},
        duration_seconds,
        speech_expected=True,
    )
    assert tech_qa["passed"] is True, tech_qa["errors"]
    assert abs(float(tech_qa["ffprobe"]["format"]["duration"]) - duration_seconds) <= 0.35

    prof = _profile(*target_profile)
    variant_qa = validate_variant_against_profile(video_file, prof, base_qa=tech_qa, speech_expected=True)
    assert variant_qa["passed"] is True, variant_qa["errors"]

    c_qa = evaluate_creative_qa(technical_qa=tech_qa, spec=spec)
    tech_qa["creative_qa"] = c_qa
    prov = build_scene_provenance(
        spec=spec,
        research=research,
        manifest=manifest,
        asset_inventory=inventory,
        creative_qa_report=c_qa,
        technical_qa=tech_qa,
    )
    assert len(prov) == len(scenes)
    assert all(len(p["audio_stems"]) == 1 and p["rendered_frames"]["rendered_mp4_passed"] for p in prov)
    summary = summarize_benchmark_run(
        case_id=case_id,
        backend_id="openai_agents",
        model_id="gpt-6-sol",
        measurement_basis="local_fixture_full_length_render",
        started_at=0.0,
        total_cost_usd=0.0,
        source_valid=True,
        render_success=True,
        repair_attempts=0,
        interventions=0,
        qa_report=tech_qa,
        mp4_sha256=file_hash(video_file),
        provenance={"scene_provenance": prov},
    )
    assert summary["scene_provenance_complete"] is True
    print(f"BENCHMARK[{case_id}]: res={summary['resolution']} dur={summary['duration_seconds']} sha={summary['mp4_sha256']}")
    return tech_qa, variant_qa, prov


def test_benchmark_catalog_defines_full_length_targets_and_rejects_12fps_reels(tmp_path):
    by_id = {c["case_id"]: c for c in BENCHMARK_CASES}
    assert by_id["mascot"]["duration_seconds"] >= 45
    assert by_id["doodle"]["duration_seconds"] >= 45
    assert by_id["animated_documentary"]["duration_seconds"] >= 60

    # 6.5: Verify 12fps fixture is explicitly rejected for compliant Instagram Reels
    import subprocess

    low_fps_mp4 = tmp_path / "low_12fps.mp4"
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-y", "-v", "error",
            "-f", "lavfi", "-i", "color=c=#1e293b:s=1080x1920:r=12:d=4",
            "-f", "lavfi", "-i", "sine=frequency=240:sample_rate=48000:duration=4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-ac", "1", "-movflags", "+faststart",
            str(low_fps_mp4),
        ],
        check=True,
        timeout=30,
    )
    reels_qa = validate_variant_against_profile(low_fps_mp4, _profile("instagram", "reels"))
    assert reels_qa["passed"] is False
    assert any("below minimum" in e for e in reels_qa["errors"])


def test_review_endpoint_persists_creative_scorecard_and_preserves_hash(tmp_path):
    conf = Config(
        database_url=f"sqlite:///{tmp_path / 'phase_cd.db'}",
        data_dir=tmp_path,
        permit_http=True,
        encryption_key=Fernet.generate_key().decode(),
        environment_workspace="phase-cd",
    )
    create_schema(conf)
    slug = bootstrap(conf, "Phase CD", "reviewer@phasecd.test", "A very secure Phase CD password 123")
    with db(conf, write=True) as session:
        ws = session.scalar(select(Workspace).where(Workspace.slug == slug))
        user = session.scalar(select(User).where(User.workspace_id == ws.id))
        vid_file = tmp_path / "sample.mp4"
        vid_file.write_bytes(b"\x00\x00\x00\x20ftypmp42" + b"0" * 128)
        from studio.storage import store_file

        v_key = f"{ws.id}/{uuid4()}"
        v_sha, v_sz = store_file(conf, v_key, vid_file)
        job = Job(
            workspace_id=ws.id, user_id=user.id, idempotency_key="sc-1", request_hash="a" * 64,
            topic="Scorecard Check", status="awaiting_review", reserved=1.0,
            applied={"render": {"width": 1080, "height": 1920, "fps": 30, "narration": True}},
            spec={"publishing": {"suggested_title": "T", "suggested_caption": "C"}, "scenes": [{"id": "s1"}]},
            research={}, brief="Brief", config={"entry_mode": "manual", "generation": {"max_cost": 1.0}, "stage3": {"destination_account_ids": []}},
        )
        session.add(job)
        session.flush()
        ver = Version(
            job_id=job.id, number=1, sha256=v_sha, spec=job.spec, research={}, qa={"passed": True},
            metadata_={"title": "T", "caption": "C", "privacy": "private", "account_ids": []}, provenance={},
        )
        session.add(ver)
        session.flush()
        from studio.db import Artifact

        session.add(Artifact(version_id=ver.id, kind="video", storage_key=v_key, sha256=v_sha, size=v_sz, mime="video/mp4", filename="video.mp4"))
        job.active_version_id = ver.id
        jid, vid, sha = job.id, ver.id, v_sha

    app = create_app(conf)
    h = {"X-Studio-Request": "1"}
    scorecard = {
        "opening_hook": 5, "story_coherence": 5, "scene_purpose": 4, "originality": 5,
        "animation_quality": 4, "character_continuity": 5, "motion_continuity": 4,
        "visual_hierarchy": 5, "typography": 5, "audio_clarity": 5,
        "music_sfx_appropriateness": 4, "pacing": 4, "ending_quality": 5,
        "overall_publishability": 5, "reviewer_notes": "Clean full-length benchmark pass.",
    }
    from studio.contracts import ReleaseMetadata

    meta = {"title": "Fireflies Explained", "caption": "Bioluminescence", "privacy": "private", "account_ids": []}
    meta_hash = digest(ReleaseMetadata.model_validate(meta).binding())
    with TestClient(app) as client:
        assert client.post(
            "/api/v1/auth/login",
            headers=h,
            json={"email": "reviewer@phasecd.test", "password": "A very secure Phase CD password 123", "workspace": slug},
        ).status_code == 200
        res = client.post(
            f"/api/v1/videos/{jid}/reviews",
            headers=h | {"Idempotency-Key": uuid4().hex},
            json={
                "decision": "approve",
                "asset_version_id": vid,
                "artifact_sha256": sha,
                "metadata": meta,
                "metadata_sha256": meta_hash,
                "confirm_publish_policy": True,
                "comments": "Approved with scorecard.",
                "creative_scorecard": scorecard,
            },
        )
        assert res.status_code == 200, res.text
        data = res.json()["data"]
        assert data["creative_scorecard"]["average_score"] == pytest.approx(4.64)
        detail = client.get(f"/api/v1/videos/{jid}").json()["data"]
        assert detail["reviews"][0]["creative_scorecard"]["opening_hook"] == 5


def test_full_length_mascot_doodle_and_documentary_benchmarks(tmp_path):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Node + Playwright + FFmpeg required for full-length benchmark rendering")

    # Case A: Mascot explainer — 45s 1080x1920 @ 30fps ("Why do fireflies glow?")
    mascot_js = b"""
const canvas = document.getElementById('c');
const ctx = canvas.getContext('2d');
window.__AVS_RENDER_FRAME__ = (frame, t, dur, w, h) => {
  if (canvas.width !== w) canvas.width = w;
  if (canvas.height !== h) canvas.height = h;
  ctx.fillStyle = '#0d1b2a';
  ctx.fillRect(0, 0, w, h);
  const pulse = 0.5 + 0.5 * Math.sin(t * 3.5);
  const wing = Math.sin(t * 22.0) * 0.45;
  const cx = w * 0.5 + Math.sin(t * 0.9) * 140;
  const cy = h * 0.48 + Math.cos(t * 1.4) * 70;
  // Glowing abdomen
  const g = ctx.createRadialGradient(cx, cy + 75, 10, cx, cy + 75, 130 + pulse * 60);
  g.addColorStop(0, 'rgba(255, 232, 102, 0.95)');
  g.addColorStop(1, 'rgba(255, 232, 102, 0.0)');
  ctx.fillStyle = g;
  ctx.beginPath(); ctx.arc(cx, cy + 75, 140 + pulse * 60, 0, Math.PI * 2); ctx.fill();
  // Wings
  ctx.fillStyle = 'rgba(226, 232, 240, 0.72)';
  ctx.save(); ctx.translate(cx - 35, cy - 10); ctx.rotate(-0.6 + wing);
  ctx.beginPath(); ctx.ellipse(-45, 0, 55, 20, 0, 0, Math.PI * 2); ctx.fill(); ctx.restore();
  ctx.save(); ctx.translate(cx + 35, cy - 10); ctx.rotate(0.6 - wing);
  ctx.beginPath(); ctx.ellipse(45, 0, 55, 20, 0, 0, Math.PI * 2); ctx.fill(); ctx.restore();
  // Head + title
  ctx.fillStyle = '#334155'; ctx.beginPath(); ctx.arc(cx, cy - 35, 36, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = '#f8fafc'; ctx.font = 'bold 46px sans-serif';
  ctx.fillText('Why Fireflies Glow', 90, 180);
};
window.__AVS_READY__ = true;
"""
    _run_authored_benchmark(
        tmp_path,
        case_id="mascot",
        style_id="mascot",
        topic="Why do fireflies glow?",
        title="Why Fireflies Glow",
        duration_seconds=45,
        width=1080,
        height=1920,
        fps=30,
        scenes=[
            {"id": "s1", "start_seconds": 0, "end_seconds": 11, "purpose": "Hook", "visual_direction": "Mascot hover", "narration": "A summer beetle carries its own living lantern.", "caption_text": "A living summer lantern", "source_claim_ids": ["c1"]},
            {"id": "s2", "start_seconds": 11, "end_seconds": 23, "purpose": "Chemistry", "visual_direction": "Luciferin reaction", "narration": "Inside its abdomen, luciferin mixes with oxygen and luciferase.", "caption_text": "Luciferin plus oxygen glows", "source_claim_ids": ["c1"]},
            {"id": "s3", "start_seconds": 23, "end_seconds": 34, "purpose": "Efficiency", "visual_direction": "Cold light diagram", "narration": "Unlike hot bulbs, almost all of this energy turns directly into cold light.", "caption_text": "Nearly heat-free cold light", "source_claim_ids": ["c1"]},
            {"id": "s4", "start_seconds": 34, "end_seconds": 45, "purpose": "Conclusion", "visual_direction": "Twilight flashes", "narration": "Each coded blink helps fireflies find partners across dark meadows.", "caption_text": "Coded flashes in the meadow", "source_claim_ids": ["c1"]},
        ],
        canvas_js=mascot_js,
        target_profile=("instagram", "reels"),
    )

    # Case B: Doodle educational explainer — 45s 1080x1920 @ 30fps ("The water cycle")
    doodle_js = b"""
const canvas = document.getElementById('c');
const ctx = canvas.getContext('2d');
window.__AVS_RENDER_FRAME__ = (frame, t, dur, w, h) => {
  if (canvas.width !== w) canvas.width = w;
  if (canvas.height !== h) canvas.height = h;
  ctx.fillStyle = '#faf7f0';
  ctx.fillRect(0, 0, w, h);
  const progress = Math.min(1, t / Math.max(1, dur));
  ctx.strokeStyle = '#1e293b'; ctx.lineWidth = 8; ctx.lineCap = 'round';
  // Progressive cycle ring
  ctx.beginPath();
  ctx.arc(w * 0.5, h * 0.52, 260, -Math.PI * 0.5, -Math.PI * 0.5 + progress * Math.PI * 2);
  ctx.stroke();
  ctx.fillStyle = '#0f172a'; ctx.font = 'bold 48px sans-serif';
  ctx.fillText('The Water Cycle', 90, 170);
  ctx.fillStyle = '#0284c7'; ctx.font = 'bold 34px sans-serif';
  ctx.fillText('Evaporation -> Condensation -> Rain', 110, 240);
};
window.__AVS_READY__ = true;
"""
    _run_authored_benchmark(
        tmp_path,
        case_id="doodle",
        style_id="doodle",
        topic="The water cycle",
        title="The Water Cycle",
        duration_seconds=45,
        width=1080,
        height=1920,
        fps=30,
        scenes=[
            {"id": "s1", "start_seconds": 0, "end_seconds": 11, "purpose": "Evaporation", "visual_direction": "Stroke upward arrows", "narration": "Sunlight warms ocean water and lifts vapor into the sky.", "caption_text": "Sunlight lifts water vapor", "source_claim_ids": ["c1"]},
            {"id": "s2", "start_seconds": 11, "end_seconds": 23, "purpose": "Condensation", "visual_direction": "Doodle cloud droplets", "narration": "High in cool air, vapor condenses onto tiny dust specks into clouds.", "caption_text": "Vapor cools into clouds", "source_claim_ids": ["c1"]},
            {"id": "s3", "start_seconds": 23, "end_seconds": 34, "purpose": "Precipitation", "visual_direction": "Rain stroke reveal", "narration": "Heavy droplets fall back over mountains and forests as rain or snow.", "caption_text": "Heavy drops fall as rain", "source_claim_ids": ["c1"]},
            {"id": "s4", "start_seconds": 34, "end_seconds": 45, "purpose": "Collection", "visual_direction": "River loop completion", "narration": "Rivers carry that water back to the sea to restart the endless loop.", "caption_text": "Rivers close the endless cycle", "source_claim_ids": ["c1"]},
        ],
        canvas_js=doodle_js,
        target_profile=("youtube", "shorts"),
    )

    # Case C: Animated documentary — 60s 1920x1080 @ 30fps ("Old coastal lighthouse")
    doc_js = b"""
const canvas = document.getElementById('c');
const ctx = canvas.getContext('2d');
window.__AVS_RENDER_FRAME__ = (frame, t, dur, w, h) => {
  if (canvas.width !== w) canvas.width = w;
  if (canvas.height !== h) canvas.height = h;
  ctx.fillStyle = '#0b192c';
  ctx.fillRect(0, 0, w, h);
  const sweep = Math.sin(t * 1.1) * 0.45;
  ctx.save(); ctx.translate(w * 0.48, h * 0.36); ctx.rotate(sweep);
  ctx.fillStyle = 'rgba(254, 240, 138, 0.36)';
  ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(w, -180); ctx.lineTo(w, 180); ctx.closePath(); ctx.fill();
  ctx.restore();
  ctx.fillStyle = '#cbd5e1'; ctx.fillRect(w * 0.46, h * 0.36, w * 0.04, h * 0.48);
  ctx.fillStyle = '#f8fafc'; ctx.font = 'bold 52px sans-serif';
  ctx.fillText('Beacon Through Coastal Fog', 100, 120);
};
window.__AVS_READY__ = true;
"""
    _run_authored_benchmark(
        tmp_path,
        case_id="animated_documentary",
        style_id="animated_documentary",
        topic="Old coastal lighthouse",
        title="Beacon Through Coastal Fog",
        duration_seconds=60,
        width=1920,
        height=1080,
        fps=30,
        scenes=[
            {"id": "s1", "start_seconds": 0, "end_seconds": 12, "purpose": "Establishing", "visual_direction": "Wide rocky coast", "narration": "For over a century, this granite tower guarded ships from jagged reefs.", "caption_text": "Guarding ships from hidden reefs", "source_claim_ids": ["c1"]},
            {"id": "s2", "start_seconds": 12, "end_seconds": 24, "purpose": "Fresnel lens", "visual_direction": "Crystal prisms closeup", "narration": "Curved glass rings bent a single flame into a beam seen twenty miles offshore.", "caption_text": "Fresnel glass bends every ray", "source_claim_ids": ["c1"]},
            {"id": "s3", "start_seconds": 24, "end_seconds": 36, "purpose": "Keepers", "visual_direction": "Staircase pan", "narration": "Keepers climbed spiral iron steps nightly to wind heavy clockwork weights.", "caption_text": "Winding the heavy lens weights", "source_claim_ids": ["c1"]},
            {"id": "s4", "start_seconds": 36, "end_seconds": 48, "purpose": "Foghorn", "visual_direction": "Waves and fog drift", "narration": "When thick mist dimmed the lamp, low brass horns echoed across the bay.", "caption_text": "Brass horns cut thick sea fog", "source_claim_ids": ["c1"]},
            {"id": "s5", "start_seconds": 48, "end_seconds": 60, "purpose": "Legacy", "visual_direction": "Sunrise pull-out", "narration": "Today solar beacons automate the watch, yet mariners still trust its cadence.", "caption_text": "Mariners still read its steady flash", "source_claim_ids": ["c1"]},
        ],
        canvas_js=doc_js,
        target_profile=("youtube", "standard"),
    )
