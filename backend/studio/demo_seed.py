"""Idempotent CEO demonstration project & genuine playable artifact seeder (offline deterministic fixtures)."""

from __future__ import annotations

import hashlib
import io
import math
import struct
import subprocess
import wave
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import NAMESPACE_URL, uuid4, uuid5

from sqlalchemy import select

from .config import Config
from .contracts import canonical, digest
from .db import (
    Artifact,
    Job,
    JobEvent,
    MediaAsset,
    Project,
    StageArtifact,
    TimelineRevision,
    Usage,
    User,
    Version,
    Workspace,
    db,
)
from .editor_service import create_edit_plan, execute_edit_session
from .media.audio import SAMPLE_RATE
from .media.sandbox_runner import dynamic_renderer_status, render_authored_project
from .storage import store_file
from .timeline import build_timeline_from_job, compile_and_render_timeline, validate_timeline_document


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel, content in sorted(files.items()):
            zf.writestr(rel, content)
    return buf.getvalue()


def _demo_mascot_project(spec: dict) -> dict[str, bytes]:
    html = b"""<!doctype html><html><body style="margin:0;background:#132338">
<canvas id="c" width="720" height="1280"></canvas>
<script type="module" src="./src/main.js"></script>
</body></html>"""
    main_js = b"""
import { drawFirefly } from './scenes/firefly.js';
const canvas = document.getElementById('c');
const ctx = canvas.getContext('2d');
window.__AVS_RENDER_FRAME__ = (frame, t, dur, w, h) => {
  if (canvas.width !== w) canvas.width = w;
  if (canvas.height !== h) canvas.height = h;
  drawFirefly(ctx, t, dur, w, h);
};
window.__AVS_READY__ = true;
"""
    scene_js = b"""
export function drawFirefly(ctx, t, dur, w, h) {
  const sky = ctx.createLinearGradient(0, 0, 0, h);
  sky.addColorStop(0, '#14263f');
  sky.addColorStop(1, '#224566');
  ctx.fillStyle = sky;
  ctx.fillRect(0, 0, w, h);

  const pulse = 0.5 + 0.5 * Math.sin(t * 4.2);
  const glow = ctx.createRadialGradient(w * 0.5, h * 0.56, 14, w * 0.5, h * 0.56, 190 + pulse * 70);
  glow.addColorStop(0, 'rgba(255, 232, 118, 0.95)');
  glow.addColorStop(1, 'rgba(255, 232, 118, 0)');
  ctx.fillStyle = glow;
  ctx.beginPath();
  ctx.arc(w * 0.5, h * 0.56, 260, 0, Math.PI * 2);
  ctx.fill();

  const flap = Math.sin(t * 14.0) * 0.42;
  ctx.fillStyle = 'rgba(218, 242, 255, 0.8)';
  ctx.save();
  ctx.translate(w * 0.5, h * 0.48);
  ctx.rotate(-0.4 + flap);
  ctx.fillRect(-120, -22, 120, 40);
  ctx.restore();
  ctx.save();
  ctx.translate(w * 0.5, h * 0.48);
  ctx.rotate(0.4 - flap);
  ctx.fillRect(0, -22, 120, 40);
  ctx.restore();

  ctx.fillStyle = '#0e1826';
  ctx.beginPath();
  ctx.ellipse(w * 0.5, h * 0.5, 34, 62, 0, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = '#fff8de';
  ctx.font = 'bold 42px sans-serif';
  ctx.fillText('Firefly Bioluminescence', 72, 160);
  ctx.font = '28px sans-serif';
  ctx.fillStyle = '#b9dcff';
  ctx.fillText(t < 3.0 ? 'Scene 1: Twilight Signal' : 'Scene 2: Cold Luciferin Glow', 72, 214);
}
"""
    audio_py = b"""import argparse, math, struct, wave
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument('--out-dir', default='audio')
p.add_argument('--duration', type=float, default=6.0)
p.add_argument('--spec', default='video_spec.json')
a = p.parse_args()
d = Path(a.out_dir); d.mkdir(parents=True, exist_ok=True)
sr = 48000; n = int(a.duration * sr)
for name, freq in (('music.wav', 261.6), ('sfx.wav', 880.0)):
    with wave.open(str(d / name), 'wb') as w:
        w.setparams((1, 2, sr, 0, 'NONE', 'not compressed'))
        w.writeframes(b''.join(struct.pack('<h', int(2800 * math.sin(2 * math.pi * freq * i / sr))) for i in range(n)))
"""
    files: dict[str, bytes] = {
        "index.html": html,
        "src/main.js": main_js,
        "src/scenes/firefly.js": scene_js,
        "src/audio_gen.py": audio_py,
        "video_spec.json": canonical(spec),
        "settings.json": canonical({"width": 720, "height": 1280, "fps": 24, "crf": 24, "preset": "fast", "narration": True, "caption": True, "music": "auto"}),
    }
    for name, freq in (("music.wav", 261.6), ("sfx.wav", 880.0)):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
            n = 6 * SAMPLE_RATE
            wav.writeframes(b"".join(struct.pack("<h", int(2400 * math.sin(2 * math.pi * freq * i / SAMPLE_RATE))) for i in range(n)))
        files[f"audio/{name}"] = buf.getvalue()
    return files


def _make_sine_wav(path: Path, freq: float, duration: float) -> None:
    n = int(duration * SAMPLE_RATE)
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        wav.writeframes(
            b"".join(struct.pack("<h", int(9500 * math.sin(2 * math.pi * freq * i / SAMPLE_RATE))) for i in range(n))
        )


def _make_fixture_clip(path: Path, color: str, duration: float = 3.0) -> None:
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y",
            "-f", "lavfi", "-i", f"color=c={color}:s=720x1280:r=24:d={duration}",
            "-f", "lavfi", "-i", f"sine=frequency=340:sample_rate=48000:duration={duration}",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            str(path),
        ],
        check=True,
    )


def seed_ceo_demo(conf: Config, workspace_slug: str = "studio") -> dict[str, str]:
    """Create a repeatable, playable CEO showcase project with hybrid timeline & AI edit revisions."""
    if not dynamic_renderer_status()["web_canvas_ready"]:
        raise RuntimeError("Playwright Chromium and FFmpeg are required to seed playable CEO demo artifacts.")

    demo_key = "ceo-demo-showcase-v1"
    with db(conf, write=True) as session:
        workspace = session.scalar(select(Workspace).where(Workspace.slug == workspace_slug))
        if workspace is None:
            raise ValueError(f"Workspace '{workspace_slug}' not found. Run bootstrap first.")
        admin = session.scalar(select(User).where(User.workspace_id == workspace.id).limit(1))
        if admin is None:
            raise ValueError("Workspace has no user.")
        existing = session.scalar(
            select(Project).where(Project.workspace_id == workspace.id, Project.creation_key == demo_key)
        )
        if existing is not None:
            return {"project_id": existing.id, "status": "already_seeded"}

        proj = Project(
            workspace_id=workspace.id,
            user_id=admin.id,
            name="CEO Showcase: Hybrid AI Video Studio",
            settings={
                "brief": "Offline deterministic demonstration showcasing source-coded mascot animation, fixture clip composition, AI editing, and cost reconciliation.",
                "audience": "Executive evaluation",
                "language": "en",
                "style_id": "mascot",
                "output_formats": ["9:16"],
                "budget_cents": 2500,
            },
            creation_key=demo_key,
            creation_hash=digest({"demo": demo_key}),
        )
        session.add(proj)
        session.flush()

        job_id = str(uuid5(NAMESPACE_URL, f"avs:ceo-demo:{workspace.id}:job"))
        attempt_ref = str(uuid4())
        spec = {
            "schema_version": "1.0.0",
            "job_id": job_id,
            "topic": "Why do fireflies glow? (CEO Demo)",
            "genre": "educational",
            "style_id": "mascot",
            "language": "en",
            "duration_target_seconds": 6,
            "format": {"width": 720, "height": 1280, "fps": 24},
            "title": "Firefly Bioluminescence — CEO Demo",
            "hook": "Nature's coldest, brightest chemical lantern.",
            "story_beats": ["Twilight signal", "Cold luciferin reaction"],
            "scenes": [
                {
                    "id": "scene-1",
                    "start_seconds": 0.0,
                    "end_seconds": 3.0,
                    "purpose": "Opening twilight signal",
                    "narration": "A firefly signals across twilight with cold bioluminescent light.",
                    "visual_direction": "Bespoke canvas firefly beating wings above twilight meadow.",
                    "caption_text": "A firefly signals across twilight with cold light.",
                    "camera": "slow push-in",
                    "animation": "wing flap and lantern glow",
                    "transition": "crossfade",
                    "music_cue": "warm synth pulse",
                    "sfx": ["shimmer@0.4"],
                    "source_claim_ids": ["c1"],
                },
                {
                    "id": "scene-2",
                    "start_seconds": 3.0,
                    "end_seconds": 6.0,
                    "purpose": "Luciferin efficiency",
                    "narration": "Luciferin turns chemical energy into pure light without heat.",
                    "visual_direction": "Glowing abdomen closeup and caption emphasis.",
                    "caption_text": "Luciferin turns chemical energy into pure cool light.",
                    "camera": "steady closeup",
                    "animation": "radial lantern bloom",
                    "transition": "cut",
                    "music_cue": "bright resolve",
                    "sfx": ["chime@3.5"],
                    "source_claim_ids": ["c1"],
                },
            ],
            "source_claims": [
                {
                    "id": "c1",
                    "claim": "Fireflies produce bioluminescence via luciferin oxidation.",
                    "source_urls": ["https://en.wikipedia.org/wiki/Firefly"],
                    "confidence": 0.96,
                }
            ],
            "audio_plan": {"voice_id": "system", "music_rights_profile": "original_synth"},
            "publishing": {
                "requires_human_approval": True,
                "suggested_title": "Why Fireflies Glow (AVS CEO Showcase)",
                "suggested_caption": "Generated & edited with Autonomous Video Studio.",
            },
        }
        brief = "Offline deterministic CEO demonstration project with bespoke canvas animation, narration stems, and hybrid timeline."

        with TemporaryDirectory(prefix="avs-ceo-demo-") as tmp:
            tmp_dir = Path(tmp)
            stems_root = tmp_dir / "stems"
            (stems_root / "assets" / "audio").mkdir(parents=True)
            s1_wav = stems_root / "assets" / "audio" / "s1.wav"
            s2_wav = stems_root / "assets" / "audio" / "s2.wav"
            _make_sine_wav(s1_wav, 440.0, 2.4)
            _make_sine_wav(s2_wav, 523.25, 2.4)

            files = _demo_mascot_project(spec)
            zbytes = _zip_bytes(files)
            manifest = {
                "schema_version": "2.0.0",
                "job_id": job_id,
                "attempt_id": attempt_ref,
                "video_spec_sha256": hashlib.sha256(canonical(spec)).hexdigest(),
                "director_brief_sha256": hashlib.sha256(brief.encode("utf-8")).hexdigest(),
                "provider_id": "self_managed_openai",
                "provider_model_id": "demo-fixture",
                "remote_session_id": f"demo_{job_id[:8]}",
                "runtime": {"engine": "web_canvas", "version": "1.0.0", "render_command": "avs-web-render --entry index.html", "working_directory": ".", "output": "video.mp4"},
                "generated_source_files": [
                    {"path": p, "sha256": hashlib.sha256(c).hexdigest(), "purpose": "CEO demo authored source"}
                    for p, c in sorted(files.items())
                    if Path(p).suffix in {".html", ".js", ".py"}
                ],
                "assets": [],
                "requested_settings": {},
                "applied_settings": {},
                "render_mode": "hybrid",
                "status": "project_ready",
                "rendered_mp4_sha256": None,
                "source_artifact_sha256": hashlib.sha256(zbytes).hexdigest(),
            }
            inventory = {
                "assets": [
                    {"path": "assets/audio/s1.wav", "kind": "narration", "scene_id": "scene-1", "start_seconds": 0.0, "end_seconds": 3.0, "duration_seconds": 2.4},
                    {"path": "assets/audio/s2.wav", "kind": "narration", "scene_id": "scene-2", "start_seconds": 3.0, "end_seconds": 6.0, "duration_seconds": 2.4},
                ],
                "tts_provider": "demo_fixture",
            }
            out_dir = tmp_dir / "render"
            rendered = render_authored_project(
                spec,
                manifest,
                zbytes,
                out_dir,
                options={"width": 720, "height": 1280, "fps": 24, "crf": 24, "preset": "fast", "narration": True, "caption": True, "music": "auto"},
                asset_inventory=inventory,
                stems_dir=stems_root / "assets" / "audio",
            )

            job = Job(
                id=job_id,
                workspace_id=workspace.id,
                project_id=proj.id,
                user_id=admin.id,
                idempotency_key=f"demo-{job_id}",
                request_hash="d" * 64,
                topic=spec["topic"],
                status="awaiting_review",
                config={"entry_mode": "manual", "generation": {"preset": "fast", "max_cost": 5.0}},
                applied={"render": {"width": 720, "height": 1280, "fps": 24, "crf": 24, "narration": True, "caption": True, "music": "auto"}},
                research={"sources": [{"url": "https://en.wikipedia.org/wiki/Firefly", "publisher": "Wikipedia", "title": "Firefly"}]},
                spec=spec,
                brief=brief,
                stage1_provider="openai",
                stage1_model="demo-fixture",
                stage2_provider="self_managed_openai",
                stage2_model="demo-fixture",
                attempt_ref=attempt_ref,
                reserved=5.0,
            )
            session.add(job)
            session.flush()

            ver = Version(
                job_id=job.id,
                number=1,
                sha256=rendered["manifest"]["files"]["video"]["sha256"],
                spec=spec,
                research=job.research,
                qa=rendered["qa"],
                metadata_={"title": spec["publishing"]["suggested_title"], "caption": spec["publishing"]["suggested_caption"], "privacy": "private", "account_ids": []},
                provenance={"demo_mode": "offline_deterministic_fixture", "generated_source_files": manifest["generated_source_files"]},
            )
            session.add(ver)
            session.flush()
            for kind, fpath in rendered["files"].items():
                aid = str(uuid4())
                key = f"{workspace.id}/{aid}"
                sha, sz = store_file(conf, key, fpath)
                session.add(Artifact(id=aid, version_id=ver.id, kind=kind, storage_key=key, sha256=sha, size=sz, mime="video/mp4" if kind == "video" else "application/octet-stream", filename=fpath.name))
            for sid, wpath in (("scene-1", s1_wav), ("scene-2", s2_wav)):
                sid_id = str(uuid4())
                s_sha, s_sz = store_file(conf, f"{workspace.id}/{sid_id}", wpath)
                session.add(StageArtifact(id=sid_id, job_id=job.id, attempt_ref=attempt_ref, scene_id=sid, sha256=s_sha, size=s_sz, provider_id="local_system", model_id="demo_fixture", voice_id="system", duration_seconds=2.4, sample_rate=SAMPLE_RATE, channels=1, codec="pcm_s16le"))

            # Add an authorized fixture clip for hybrid timeline demonstration
            clip_file = tmp_dir / "fixture_broll.mp4"
            _make_fixture_clip(clip_file, "#1e5f74", duration=3.0)
            clip_id = str(uuid4())
            c_sha, c_sz = store_file(conf, f"{workspace.id}/{clip_id}", clip_file)
            session.add(
                MediaAsset(
                    id=clip_id,
                    project_id=proj.id,
                    user_id=admin.id,
                    label="Fixture B-roll clip (Offline Demo)",
                    source_type="generated",
                    role="source",
                    rights="authorized_reuse",
                    source_sha256=c_sha,
                    sha256=c_sha,
                    size=c_sz,
                    mime="video/mp4",
                    details={"original_format": "MP4", "duration_seconds": 3.0, "width": 720, "height": 1280, "fps": 24, "has_audio": True, "demo_fixture": True},
                )
            )
            job.active_version_id = ver.id
            session.add(JobEvent(job_id=job.id, status="awaiting_review", message="CEO demo showcase project ready for review and AI editing.", details={"notification_kind": "ready_for_review"}))
            session.add(Usage(workspace_id=workspace.id, project_id=proj.id, job_id=job.id, provider="self_managed_openai", model="demo-fixture", stage="production", metrics={"outcome": "completed", "demo_fixture": True}, amount=0.02, basis="estimated"))

            tl_doc = build_timeline_from_job(session, job)
            # Replace second scene with the fixture B-roll clip so timeline is genuinely hybrid!
            v_clips = tl_doc["tracks"][0]["clips"]
            if len(v_clips) >= 2:
                v_clips[1]["clip_type"] = "video_clip"
                v_clips[1]["label"] = "Fixture B-roll clip"
                v_clips[1]["source_in_frame"] = 0
                v_clips[1]["source_out_frame"] = v_clips[1]["duration_frames"]
                v_clips[1]["source_ref"] = {"kind": "media_asset", "asset_id": clip_id, "sha256": c_sha}
            validated = validate_timeline_document(session, workspace.id, tl_doc)
            tl_rev = TimelineRevision(
                workspace_id=workspace.id,
                project_id=proj.id,
                job_id=job.id,
                version_number=1,
                timebase_fps=validated["fps"],
                width=validated["width"],
                height=validated["height"],
                total_frames=validated["total_frames"],
                timeline_json=validated,
                sha256=digest(validated),
                edit_instruction="Initial hybrid CEO demo timeline",
                status="draft",
                created_by=admin.id,
            )
            session.add(tl_rev)
            session.flush()
            compile_and_render_timeline(conf, session, tl_rev, workspace_id=workspace.id, actor_id=admin.id)
            tl_rev_id = tl_rev.id

    # Create an AI edit demonstrating before/after version preservation!
    class _ActorProxy:
        def __init__(self, u: User):
            self.id = u.id
            self.workspace_id = u.workspace_id
            self.roles = u.roles

    with db(conf) as session:
        actor = _ActorProxy(session.get(User, admin.id))
    edit_row = create_edit_plan(
        conf,
        actor,
        tl_rev_id,
        instruction="Make captions larger and change transition to fade_black",
    )
    execute_edit_session(conf, actor, edit_row.id, expected_base_revision_id=tl_rev_id, confirm_budget=True)
    return {"project_id": proj.id, "job_id": job.id, "timeline_v1_id": tl_rev_id, "edit_session_id": edit_row.id, "status": "seeded"}
