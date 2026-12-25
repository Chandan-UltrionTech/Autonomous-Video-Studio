"""Comprehensive integration tests for LangGraph multi-agent orchestration, persistence, scenes, editing, and security."""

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

import httpx
import pytest
from fastapi.testclient import TestClient
from studio.agents.contracts import ContinuityBible, CreativeBible, ShotPlan, ShotSpec
from studio.agents.model_policy import resolve_agent_model_policy
from studio.agents.registry import enforce_tool_permission, list_registered_skills, resolve_skills_for_role
from studio.agents.runtime import AgentRuntime
from studio.agents.specialists.critic import run_film_critic
from studio.api import create_app
from studio.config import Config
from studio.contracts import Error
from studio.db import Job, MediaAsset, ProductionRun, bootstrap, create_schema, db
from studio.media.sandbox_runner import dynamic_renderer_status
from studio.providers.speech import OpenAIRealtimeSpeech
from studio.timeline import build_timeline_from_job
from studio.worker import Worker


def _zip_bytes(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path, content in files.items():
            zf.writestr(path, content)
    return buf.getvalue()


def _flight_stems():
    """Original deterministic audio fixture. Wing pulses share the scene's phase."""
    from array import array

    rate = 48000
    tracks = {"music": array("h"), "sfx": array("h")}
    for frame in range(rate * 6):
        t = frame / rate
        env = min(1., t * 20, (6-t) * 3)
        wing = (0.5 + 0.5 * math.cos(22*t)) ** 7
        flutter = math.sin(math.tau * 145*t + 3*math.sin(22*t))
        tracks["sfx"].append(round(1600 * env * wing * flutter))
        note = 0.
        for start, hz in ((0., 293.66), (.48, 440), (1.25, 587.33), (2.5, 659.26), (4., 440), (4.5, 587.33)):
            age = t - start
            if age >= 0:
                note += math.sin(math.tau * hz * age) * min(1., age*100) * math.exp(-2*age)
        tracks["music"].append(round(3100 * env * note))
    files = {}
    for name, samples in tracks.items():
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as stream:
            stream.setparams((1, 2, rate, 0, "NONE", "not compressed"))
            stream.writeframes(samples.tobytes())
        files[f"audio/{name}.wav"] = buffer.getvalue()
    return files


def _scene_js(color: str, title: str) -> bytes:
    return f"""export function renderScene(ctx, t, dur, w, h) {{
  ctx.fillStyle = '{color}';
  ctx.fillRect(0, 0, w, h);
  const pulse = 0.5 + 0.5 * Math.sin(t * 4.0);
  ctx.fillStyle = '#ffe878';
  ctx.beginPath();
  ctx.arc(w / 2, h * 0.52, 80 + pulse * 30, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = '#f8fafc';
  ctx.font = 'bold 40px sans-serif';
  ctx.fillText({json.dumps(title)}, 60, 140);
}}
""".encode("utf-8")


def _full_project_files(title: str = "Multi-Agent Video") -> dict[str, bytes]:
    html = b"""<!doctype html><html><body style="margin:0;background:#16293d">
<canvas id="c" width="720" height="1280"></canvas>
<script type="module" src="./src/main.js"></script>
</body></html>"""
    main_js = b"""import { renderScene } from './scenes/scene.js';
const canvas = document.getElementById('c');
const ctx = canvas.getContext('2d');
window.__AVS_RENDER_FRAME__ = (frame, t, dur, w, h) => {
  if (canvas.width !== w) canvas.width = w;
  if (canvas.height !== h) canvas.height = h;
  renderScene(ctx, t, dur, w, h);
};
window.__AVS_READY__ = true;
"""
    return {
        "index.html": html,
        "src/main.js": main_js,
        "src/scenes/scene.js": _scene_js("#1b314b", title),
    }


def _manifest_for(files: dict[str, bytes], zbytes: bytes, settings: dict, sid: str) -> bytes:
    return json.dumps(
        {
            "schema_version": "2.0.0",
            "job_id": settings["job_id"],
            "attempt_id": settings["attempt_id"],
            "video_spec_sha256": settings["video_spec_sha256"],
            "director_brief_sha256": settings["director_brief_sha256"],
            "provider_id": "openai_agents",
            "provider_model_id": "gpt-6-sol",
            "remote_session_id": sid,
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
            "assets": [],
            "requested_settings": {},
            "applied_settings": {},
            "render_mode": "hybrid",
            "status": "project_ready",
            "rendered_mp4_sha256": None,
            "source_artifact_sha256": hashlib.sha256(zbytes).hexdigest(),
        }
    ).encode("utf-8")


def _install_fixture_providers(
    monkeypatch, *, vision_seen: list[bool] | None = None, coding_inputs: list[dict] | None = None,
    fact_check_length_probe: str | None = None,
    claim_answers_topic: bool = True,
    l1_labels: list[str] | None = None,
):
    sessions: dict[str, dict] = {}
    turn_counter = 0
    real_client = httpx.Client

    def fixture_narration(self, text, direction, destination):
        samples = bytearray()
        for i in range(24_000):
            samples.extend(struct.pack("<h", int(7000 * math.sin(2 * math.pi * 240 * (i / 24_000)))))
        with wave.open(str(destination), "wb") as wav:
            wav.setparams((1, 2, 24_000, 0, "NONE", "not compressed"))
            wav.writeframes(samples * (20 if l1_labels else 1))

    monkeypatch.setattr(OpenAIRealtimeSpeech, "synthesize", fixture_narration)

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal turn_counter
        host, path = req.url.host, req.url.path
        if host == "api.crossref.org":
            return httpx.Response(
                200,
                json={
                    "message": {
                        "items": [
                            {
                                "title": ["How to pick your first AI project" if l1_labels else "Why Fireflies Glow: Bioluminescence Chemistry"],
                                "DOI": "10.1000/firefly1",
                                "publisher": "Science Press",
                                "abstract": ("Pick your first AI project by scoring a small list of workflows."
                                             if l1_labels else "Luciferin reacts with oxygen and luciferase."),
                                "published": {"date-parts": [[2025, 1]]},
                            }
                        ]
                    }
                },
            )
        if host == "en.wikipedia.org":
            return httpx.Response(
                200,
                json={"query": {"search": [{"pageid": 12345, "title": "Firefly", "snippet": "Bioluminescent beetles."}]}},
            )
        if host == "api.openai.com" and path == "/v1/responses":
            payload = json.loads(req.content)
            schema_props = payload["text"]["format"]["schema"]["properties"]
            inp = payload["input"]
            if isinstance(inp, list):
                for item in inp:
                    for part in item.get("content", []):
                        if part.get("type") == "input_image" and vision_seen is not None:
                            vision_seen.append(True)
            if "script_notes" in schema_props:
                out = {"script_notes": [{"scene_id": "scene-1", "criterion": "hook",
                                         "problem": "Opening lacks visible stakes.",
                                         "repair": "Stage a hesitant launch before the wingbeat."}]}
            elif "main_message" in schema_props:
                assert "subject-specific visual premise" in json.dumps(inp)
                assert "verified observation from an authored illustration" in json.dumps(inp)
                out = {
                    "title": "Why Fireflies Glow",
                    "audience": "Curious learners",
                    "purpose": "Explain bioluminescence clearly",
                    "main_message": "Fireflies create cold light using luciferin and oxygen.",
                    "tone": "Wonder and clarity",
                    "visual_language": "Deep twilight blues with warm amber glow",
                    "narrative_approach": "Hook, biochemical reveal, resolution",
                    "animation_style": "mascot",
                    "color_palette": ["#16293d", "#ffe878", "#5ec2b7"],
                    "typography_direction": "Clean sans-serif bold headlines",
                    "creative_constraints": ["No pure black frames", "Keep captions readable"],
                    "audio_identity": "Warm curious narrator with subtle shimmer SFX",
                    "restrictions": ["Cite retrieved sources only"],
                }
            elif "claims" in schema_props:
                out = {
                    "claims": [
                        {
                            "id": "claim-1",
                            "claim": ("Pick your first AI project by scoring a small list of workflows."
                                      if l1_labels else "Firefly light comes from luciferin reacting with oxygen."),
                            "source_urls": ["https://doi.org/10.1000/firefly1"],
                            "confidence": 0.92,
                            "uncertainty_note": "",
                        }
                    ],
                    "contradictions": [],
                }
            elif "claim_checks" in schema_props:
                inp_str = inp if isinstance(inp, str) else json.dumps(inp)
                ctx = json.loads(inp_str.split("EVIDENCE LEDGER:\n", 1)[1].split("\n\nACTIVE SPECIALIST SKILLS:", 1)[0])
                by_url = {source["url"]: source for source in ctx["sources"]}
                rationale = "Fixture excerpt supports the claim."
                if fact_check_length_probe:
                    fields = schema_props["claim_checks"]["items"]["properties"]
                    if fact_check_length_probe == "invalid" or "maxLength" not in fields["rationale"]:
                        rationale = "An unconstrained explanation. " * 20
                out = {"claim_checks": [
                    {"claim_id": claim["id"], "verdict": "supported", "rationale": rationale,
                     "answers_topic": claim_answers_topic,
                     "excerpts": [{"url": url, "quote": by_url[url]["excerpt"]}
                                  for url in claim["source_urls"] if len(by_url[url].get("excerpt", "")) >= 16]}
                    for claim in ctx["claims"]
                ]}
            elif "entities" in schema_props:
                out = {
                    "entities": [
                        {
                            "entity_id": "firefly-mascot",
                            "kind": "character",
                            "name": "Lumi",
                            "visual_invariants": ["Amber glowing tail", "Translucent cyan wings"],
                            "palette": ["#ffe878", "#5ec2b7"],
                            "approved_exceptions": [],
                        }
                    ],
                    "global_invariants": ["Maintain #16293d twilight backdrop"],
                    "continuity_warnings": [],
                }
            elif "story_beats" in schema_props:
                inp_str = inp if isinstance(inp, str) else json.dumps(inp)
                ctx = json.loads(inp_str.split("SCREENPLAY CONTEXT:\n", 1)[1].split("\n\nACTIVE SPECIALIST SKILLS:", 1)[0])
                sched = ctx["scene_schedule"]
                if not ctx["valid_claim_ids"] and len(sched) == 1 and schema_props["scenes"].get("maxItems", 1) > 1:
                    assert "Choose between one and" in inp_str
                    sched = [{"id": "scene-1", "start_seconds": 0, "end_seconds": 2.5},
                             {"id": "scene-2", "start_seconds": 2.5, "end_seconds": ctx["duration_target_seconds"]}]
                elif len(sched) == 2 and (
                    "Treat the schedule times as suggestions" in inp_str or "Choose between one and" in inp_str
                ):
                    cut = sched[0]["end_seconds"] - 1
                    sched[0]["end_seconds"] = cut
                    sched[1]["start_seconds"] = cut
                out = {
                    "title": "How to pick your first AI project" if l1_labels else "How Fireflies Make Cold Light",
                    "hook": "Why can a tiny beetle glow without burning up?",
                    "story_beats": ["Hook", "Chemical reveal"],
                    "scenes": [
                        {
                            "id": s["id"],
                            "start_seconds": s["start_seconds"],
                            "end_seconds": s["end_seconds"],
                            "purpose": l1_labels[idx] if l1_labels else f"Beat {idx + 1}",
                            "narration": l1_labels[idx] if l1_labels else (
                                ("Lumi borrowed the moon." if idx == 0 else "")
                                if not ctx["valid_claim_ids"] else "Tiny fireflies mix luciferin and oxygen for cool bright light."
                            ),
                            "emotional_tone": "curious",
                            "source_claim_ids": ctx["valid_claim_ids"][:1],
                        }
                        for idx, s in enumerate(sched)
                    ],
                }
            elif "shots" in schema_props:
                if fact_check_length_probe == "failed_repair":
                    assert "Stage a hesitant launch" in json.dumps(inp)
                inp_str = inp if isinstance(inp, str) else json.dumps(inp)
                assert "what motivates the next cut" in inp_str
                ctx = json.loads(inp_str.split("STORYBOARD CONTEXT:\n", 1)[1].split("\n\nACTIVE SPECIALIST SKILLS:", 1)[0])
                scenes = ctx["screenplay"]["scenes"]
                out = {
                    "suggested_title": "How Fireflies Glow",
                    "suggested_caption": "Bioluminescence explained in seconds.",
                    "shots": [
                        {
                            "scene_id": s["id"],
                            "visual_direction": "Glowing firefly hovering over twilight meadow with pulsing orb",
                            "camera": "slow dolly push-in",
                            "composition": "centered mascot with safe bottom caption zone",
                            "animation": "wing flutter and radial luciferin pulse",
                            "transition": "crossfade",
                            "caption_text": s["narration"],
                            "sfx": ["shimmer@0.5"],
                            "music_cue": "gentle celesta pulse",
                        }
                        for s in scenes
                    ],
                }
                if intervals := ctx.get("scene_frame_intervals"):
                    for shot in out["shots"]:
                        start, end = intervals[shot["scene_id"]]
                        shot["duration_frames"] = end - start
                    first = out["shots"][0]
                    second = first | {
                        "camera": "macro rack focus",
                        "duration_frames": first["duration_frames"] // 2,
                    }
                    first["duration_frames"] -= second["duration_frames"]
                    out["shots"].insert(1, second)
            else:
                out = {
                    "overall_verdict": "pass",
                    "affected_scene_ids": [],
                    "subjective_judgments": [],
                }
                if fact_check_length_probe == "failed_repair" and "subjective_judgments" in schema_props:
                    finding = schema_props["subjective_judgments"]["items"]["properties"]
                    out = {"overall_verdict": "revise", "affected_scene_ids": ["scene-1"],
                           "subjective_judgments": [{
                               "issue_id": "opening", "severity": "warning", "affected_scene_ids": ["scene-1"],
                               "criterion": "hook", "confidence": .8, "summary": "Static opening",
                               "evidence": "Wide empty opening", "proposed_repair": "Open on the wings",
                               "sample_ids": finding["sample_ids"]["items"]["enum"][:1], "repair_route": "source_code",
                           }]}
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "model": payload["model"],
                    "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(out)}]}],
                    "usage": {"input_tokens": 300, "output_tokens": 180},
                },
            )
        if host == "api.openai.com" and path == "/v1/agents/sessions":
            turn_counter += 1
            body = json.loads(req.content)
            mounted = {
                f["path"].removeprefix("/workspace/job-input/"): __import__("base64").b64decode(f["data"])
                for f in body["environment"]["files"]
            }
            if coding_inputs is not None:
                coding_inputs.append(mounted)
            settings = json.loads(mounted["settings.json"])
            sid = f"sess_lg_{turn_counter}"
            files = _full_project_files(title=f"Glow {turn_counter}")
            if fact_check_length_probe == "failed_repair":
                files.update(_flight_stems())
                mounted_skills = json.loads(mounted["skill_guidance.json"])["read_only_resources"]
                resource = next(entry for entry in mounted_skills.values() if "execution" in entry)
                curve = resource["files"]["generated/motion.json"]
                assert hashlib.sha256(curve.encode()).hexdigest() == resource["execution"]["output_sha256"]
                wing = json.loads(resource["files"]["wing.json"])["path"]
                files["src/scenes/scene.js"] = ("""
export function renderScene(ctx,t,dur,w,h) {
  const track = """ + curve + """;
  const wing = new Path2D(""" + json.dumps(wing) + """);
  const i = Math.min(60, Math.round(t*32));
  const rise = track.samples[i];
  const sky = ctx.createLinearGradient(0,0,0,h);
  sky.addColorStop(0,'#081737'); sky.addColorStop(1,'#214655');
  ctx.fillStyle = sky; ctx.fillRect(0,0,w,h);
  ctx.save(); ctx.translate(w/2,h*(.84-.35*rise)+Math.sin(4*t)*25);
  ctx.scale(w/720,w/720);
  const halo = ctx.createRadialGradient(0,60,0,0,60,110+40*Math.sin(5*t));
  halo.addColorStop(0,'#fff690'); halo.addColorStop(1,'#ffd95300');
  ctx.fillStyle=halo; ctx.fillRect(-180,-120,360,360);
  for (const sign of [-1,1]) {
    ctx.save(); ctx.scale(sign,1); ctx.rotate(.4*Math.cos(22*t));
    ctx.fillStyle='#b7f9f0ad'; ctx.strokeStyle='#ecffff'; ctx.lineWidth=2;
    ctx.fill(wing); ctx.stroke(wing); ctx.restore();
  }
  for (const [x,y,a,b,c] of [[0,30,27,63,'#ffc63f'],[0,-8,32,50,'#172639'],
      [0,-57,45,38,'#142136'],[-18,-62,10,13,'white'],[18,-62,10,13,'white'],
      [-16,-66,5,8,'#09182b'],[20,-66,5,8,'#09182b']]) {
    ctx.beginPath();ctx.ellipse(x,y,a,b,0,0,Math.PI*2);ctx.fillStyle=c;ctx.fill();
  }
  ctx.restore();
}
""").encode()
            zbytes = _zip_bytes(files)
            manifest = _manifest_for(files, zbytes, settings, sid)
            sessions[sid] = {
                "turn": f"turn_{sid}",
                "artifacts": {
                    "art_zip": ("/workspace/outputs/project.zip", zbytes),
                    "art_man": ("/workspace/outputs/production-manifest.json", manifest),
                    "art_log": ("/workspace/outputs/build-log.txt", b"syntax ok"),
                },
            }
            return httpx.Response(200, json={"id": sid, "environment": {"id": "env_mock"}})
        if host == "api.openai.com" and path.startswith("/v1/agents/sessions/"):
            parts = path.split("/")
            sid = parts[4]
            info = sessions[sid]
            if len(parts) == 5:
                return httpx.Response(200, json={"id": sid, "status": "idle", "spend_control": {"consumed": 5}})
            if path.endswith("/turns"):
                return httpx.Response(200, json={"data": [{"id": info["turn"], "status": "completed"}], "has_more": False})
            if path.endswith("/artifacts"):
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            {"id": aid, "path": apath, "turn_id": info["turn"], "size_bytes": len(raw)}
                            for aid, (apath, raw) in info["artifacts"].items()
                        ],
                        "has_more": False,
                    },
                )
            if "/artifacts/" in path and path.endswith("/content"):
                aid = parts[6]
                return httpx.Response(200, content=info["artifacts"][aid][1])
        return httpx.Response(404, json={"error": {"message": f"Unhandled {host}{path}"}})

    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))


@pytest.mark.parametrize("override,expected", [(None, 900), ({"max_retries": 1}, 900), ({"timeout_seconds": 45}, 45)])
def test_coding_timeout_uses_specialist_default_or_explicit_override(override, expected):
    policy = resolve_agent_model_policy(
        stage1_selection={"provider": "anthropic"},
        stage2_selection={"provider": "claude_managed"},
        job_policy={"video_coder": override},
    )
    assert policy["video_coder"]["timeout_seconds"] == expected
    assert policy["screenwriter"]["timeout_seconds"] == 180


@pytest.mark.parametrize("remote_status", ["running", "completed"])
def test_expired_project_coding_wait_reconciles_the_pinned_session_once(monkeypatch, remote_status):
    from studio.agents.specialists import video_coder

    polled = []

    class Driver:
        provider_id = "claude_managed"

        def poll_execution(self, credentials, remote_id):
            polled.append(remote_id)
            return {"status": remote_status}

    monkeypatch.setattr(video_coder, "sleep", lambda _: pytest.fail("An expired wait must not sleep"))
    if remote_status == "completed":
        assert video_coder._wait_for_coding_driver(Driver(), {}, "pinned-session", 0, project_deadline=True) == {
            "status": "completed",
        }
    else:
        with pytest.raises(Error) as exc:
            video_coder._wait_for_coding_driver(Driver(), {}, "pinned-session", 0, project_deadline=True)
        assert exc.value.code == "TIMEOUT"
        assert not exc.value.retriable
    assert polled == ["pinned-session"]


def test_agent_model_policy_permissions_and_skills():
    policy = resolve_agent_model_policy(
        stage1_selection={"provider": "openai", "model": "gpt-5.4-mini", "reasoning_effort": "low"},
        stage2_selection={"provider": "self_managed_openai", "model": "gpt-5.4-mini", "reasoning_effort": "medium"},
        job_policy={"director": {"provider": "anthropic", "model": "claude-sonnet-5-5", "reasoning_effort": "high"}},
    )
    assert policy["director"]["provider"] == "anthropic"
    assert policy["director"]["model"] == "claude-sonnet-5-5"
    assert policy["screenwriter"]["provider"] == "openai"
    assert policy["video_coder"]["provider"] == "self_managed_openai"

    # Tool permission boundary: researcher cannot call publishing or coding tools
    with pytest.raises(Error) as exc:
        enforce_tool_permission("researcher", "coding_agent_driver")
    assert exc.value.code == "TOOL_PERMISSION_DENIED"

    # Skills progressive resolution distinguishes registered vs delivered
    skills = list_registered_skills()
    assert len(skills) >= 10
    res = resolve_skills_for_role("director", style_id="animated_documentary", provider="openai")
    assert any(s["id"] == "documentary-storytelling" and s["state"] == "delivered" for s in res["delivered"])


@pytest.mark.parametrize("fact_check_length_probe", ["schema", "invalid", "fiction", "failed_repair"])
def test_langgraph_production_pipeline_interrupt_resume_and_security(tmp_path: Path, monkeypatch, fact_check_length_probe):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Node + Playwright + FFmpeg required")

    monkeypatch.setenv("OPENAI_API_KEY", "fixture-openai-key")
    monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
    monkeypatch.setenv("STUDIO_ENCRYPTION_KEY", "a" * 32)
    conf = Config(data_dir=tmp_path, permit_http=True, environment_workspace="lg-studio")
    create_schema(conf)
    slug = bootstrap(conf, "LG Studio", "admin@lg.test", "Very Secure Password 123")
    other_slug = bootstrap(conf, "Other Studio", "other@lg.test", "Very Secure Password 456")

    failed_repair = fact_check_length_probe == "failed_repair"
    if failed_repair:
        from studio.agents.graphs import production
        from studio.contracts import Error
        original = production.run_video_coder

        def fail_second(*args, **kwargs):
            if kwargs.get("repair_error"):
                raise Error("RENDER_FAILED", "Injected failure in second render.", 422)
            return original(*args, **kwargs)

        monkeypatch.setattr(production, "run_video_coder", fail_second)
    vision_seen: list[bool] = []
    coding_inputs: list[dict] = []
    _install_fixture_providers(
        monkeypatch, vision_seen=vision_seen, coding_inputs=coding_inputs,
        fact_check_length_probe=fact_check_length_probe,
    )

    if failed_repair:
        fact_check_length_probe = "fiction"
    app = create_app(conf)
    client = TestClient(app, base_url="http://127.0.0.1:5173")
    login = client.post(
        "/api/v1/auth/login",
        headers={"x-studio-request": "1"},
        json={"email": "admin@lg.test", "password": "Very Secure Password 123", "workspace": slug},
    )
    assert login.status_code == 200
    proj = client.post(
        "/api/v1/projects",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
        json={"schema_version": "1.0.0", "name": "Firefly Documentary"},
    ).json()["data"]

    # Add an authorized PNG still reference to test reference delivery + continuity
    png_buf = io.BytesIO()
    from PIL import Image
    Image.new("RGBA", (128, 128), (30, 80, 120, 255)).save(png_buf, format="PNG")
    png_bytes = png_buf.getvalue()
    png_sha = hashlib.sha256(png_bytes).hexdigest()
    asset_id = str(uuid4())
    with db(conf, write=True) as session:
        session.add(
            MediaAsset(
                id=asset_id,
                project_id=proj["id"],
                user_id=login.json()["data"]["id"],
                label="Firefly Character Sheet",
                source_type="upload",
                role="character",
                rights="authorized_reuse",
                source_sha256=png_sha,
                sha256=png_sha,
                size=len(png_bytes),
                mime="image/png",
                details={"width": 128, "height": 128, "original_format": "PNG", "palette_on_white": ["#1e5078"]},
            )
        )
    ref_file = conf.data_dir / "objects" / f"{login.json()['data']['workspace_id']}/{asset_id}"
    ref_file.parent.mkdir(parents=True, exist_ok=True)
    ref_file.write_bytes(png_bytes)

    skill_ids = []
    if failed_repair:
        package = _zip_bytes({
            "SKILL.md": b"---\nname: wing-beat\ndescription: Lift and settle\navs-motion: 1.0\nlicense: MIT\n---\nUse the supplied wing contour and motion track for takeoff.",
            "motion.avs": b"1 t -6 * exp t 12 * cos * -",
            "wing.json": b'{"path":"M 8 -8 C 45 -126 215 -156 164 -78 Q 123 -16 8 -8 Z M 8 -8 Q 95 -65 160 -104 M 74 -49 Q 105 -48 131 -49 M 91 -59 L 112 -108"}',
        })
        headers = {"x-studio-request": "1"}
        pkg = client.post("/api/v1/skills/import", params={"supported_roles": "video_coder"},
                          headers=headers | {"Content-Type": "application/zip"}, content=package).json()["data"]
        v = pkg["active_version"]
        decision = client.post(f"/api/v1/skills/{pkg['id']}/versions/{v['id']}/security-review", headers=headers,
                               json={"decision": "approved", "package_sha256": v["package_sha256"],
                                     "reason": "Reviewed fixture arithmetic and vector paths."})
        assert decision.status_code == 200
        skill_ids.append(pkg["id"])

    # Queue a LangGraph-enabled job with creative plan review gate
    create_res = client.post(
        "/api/v1/videos",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
        json={
            "schema_version": "1.0.0",
            "entry_mode": "manual",
            "project_id": proj["id"],
            "reference_asset_ids": [asset_id],
            "skill_ids": skill_ids,
            "reference_vision": True,
            "topic": "A firefly borrows the moon" if fact_check_length_probe == "fiction" else "Why do fireflies glow?",
            "genre": "fictional_comedy" if fact_check_length_probe == "fiction" else "science",
            "style_id": "mascot",
            "language": "en",
            "target_duration_seconds": 6,
            "aspect_ratio": "9:16",
            "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
            "stage2": {"provider": "openai_agents", "model": "gpt-6-sol", "execution_mode": "hybrid"},
            "stage3": {"destination_account_ids": [], "approval_required": True},
            "generation": {
                "preset": "studio" if fact_check_length_probe == "fiction" else "fast",
                "max_cost": 5.0,
                "review_creative_plan": True,
            },
            "execution": {
                "workflow_engine": "langgraph_v1",
                "multi_agent_stage1": True,
                "reference_vision": True,
                "scene_parallel": False,
                "script_review": failed_repair,
                "creative_critic": fact_check_length_probe == "fiction",
                "max_repair_cycles": 1,
            },
        },
    )
    assert create_res.status_code == 202, create_res.text
    job_id = create_res.json()["data"]["job_id"]

    # Step 1: Worker runs LangGraph until human creative plan interrupt
    worker = Worker(conf)
    assert worker.process_one() is True

    job_after_interrupt = client.get(f"/api/v1/videos/{job_id}").json()["data"]
    run_summary = client.get(f"/api/v1/videos/{job_id}/production-run").json()["data"]
    if fact_check_length_probe == "invalid":
        error = job_after_interrupt["error"]
        assert job_after_interrupt["status"] == "failed"
        assert error["code"] == "SPEC_INVALID"
        assert '["claim_checks",0,"rationale"]' in error["message"]
        assert "maxLength=400" in error["message"]
        assert "unconstrained explanation" not in error["message"]
        assert run_summary["run"]["current_node"] == "fact_check"
        assert run_summary["run"]["error"]["message"] == error["message"]
        assert not coding_inputs
        return
    assert job_after_interrupt["status"] == "awaiting_plan_review", job_after_interrupt["error"]
    assert vision_seen, "Reference vision image bytes should be delivered to the vision-capable model"

    assert run_summary["run"]["status"] == "interrupted"
    plan_roles = {ar["agent_id"] for ar in run_summary["agent_runs"]}
    assert plan_roles >= {"director", "reference_continuity", "screenwriter", "storyboard"}
    if fact_check_length_probe == "fiction":
        assert plan_roles.isdisjoint({"researcher", "fact_checker"})
        assert [(scene["start_seconds"], scene["end_seconds"]) for scene in job_after_interrupt["spec"]["scenes"]] == [
            (0, 2.5), (2.5, 6.0),
        ]
    else:
        assert plan_roles >= {"researcher", "fact_checker"}

    # Regenerate the tracked plan, then approve its replacement through the resume alias.
    plan = job_after_interrupt["creative_plan"]
    headers = {"x-studio-request": "1"}
    resume_path = f"/api/v1/videos/{job_id}/production-run/resume"
    assert client.post(resume_path, headers=headers, json={"decision": "approve"}).status_code == 422
    assert client.post(
        resume_path, headers=headers,
        json={"plan_id": plan["id"], "plan_sha256": "0" * 64, "decision": "approve"},
    ).status_code == 409
    regenerate = client.post(
        f"/api/v1/videos/{job_id}/creative-plan/review", headers=headers,
        json={
            "plan_id": plan["id"], "plan_sha256": plan["sha256"], "decision": "regenerate",
            "feedback": "Use the chosen character in the lead scene.",
            "reference_assignments": [{"scene_id": "scene-1", "asset_ids": [asset_id]}],
        },
    )
    assert regenerate.status_code == 200, regenerate.text
    assert Worker(conf).process_one() is True
    regenerated = client.get(f"/api/v1/videos/{job_id}").json()["data"]
    assert regenerated["status"] == "awaiting_plan_review"
    replacement = regenerated["creative_plan"]
    assert replacement["id"] != plan["id"]
    assert replacement["number"] == 2
    approve_plan = client.post(
        resume_path, headers=headers,
        json={"plan_id": replacement["id"], "plan_sha256": replacement["sha256"], "decision": "approve"},
    )
    assert approve_plan.status_code == 200, approve_plan.text
    assert approve_plan.json()["data"]["job"]["status"] == "generating"
    assert approve_plan.json()["data"]["production_run"]["status"] == "interrupted"
    assert worker.process_one() is True

    final_job = client.get(f"/api/v1/videos/{job_id}").json()["data"]
    assert final_job["status"] == "awaiting_review"
    assert len(final_job["versions"]) == 1
    assert any(a["kind"] == "video" for a in final_job["versions"][0]["artifacts"])
    assert len(coding_inputs) == 1
    delivered_spec = json.loads(coding_inputs[0]["video_spec.json"])
    assert delivered_spec["scenes"]
    if fact_check_length_probe == "fiction":
        assert delivered_spec["source_claims"] == []
        assert all(not scene["source_claim_ids"] for scene in delivered_spec["scenes"])
        assert delivered_spec["scenes"][1]["narration"] == delivered_spec["scenes"][1]["caption_text"] == ""
    assert len(coding_inputs[0]["director_brief.md"].strip()) >= 300
    assert b"macro rack focus" in coding_inputs[0]["director_brief.md"]

    final_run = client.get(f"/api/v1/videos/{job_id}/production-run").json()["data"]
    assert final_run["run"]["status"] == "completed"
    assert {ar["agent_id"] for ar in final_run["agent_runs"]} >= plan_roles | {"audio_director", "video_coder", "critic"}
    assert {ca["artifact_type"] for ca in final_run["creative_artifacts"]} >= {"creative_bible", "evidence_ledger", "reference_spec", "continuity_bible", "screenplay", "shot_plan", "audio_plan", "critique_report"}
    if fact_check_length_probe == "fiction":
        version = final_job["versions"][0]
        critique = version["qa"]["creative_qa"]
        assert critique["analysis_basis"] == "ordered_frame_samples"
        if failed_repair:
            with db(conf) as session:
                saved = session.get(Job, job_id).applied["repair_recovery"]
                assert saved["failure"] == "RENDER_FAILED"
                assert saved["restored_sha256"] == version["sha256"]
            assert critique["overall_verdict"] == "revise"
            audio = version["qa"]["audio_info"]
            assert audio["stem_mix_version"] == "1.1"
            assert audio["sfx_stem"] and audio["music_stem"] and len(audio["stems"]) == 3
            assert final_job["creative_plan"]["script_review"]["script_notes"][0]["criterion"] == "hook"
            assert any(a["artifact_type"] == "script_review" for a in final_run["creative_artifacts"])
        else:
            assert critique["overall_verdict"] == "human_review_required"
        assert critique["coverage"]["video_sha256"] == version["sha256"]
        assert not critique["coverage"]["full_av_review"]
        audio_plan = next(item["payload"] for item in final_run["creative_artifacts"] if item["artifact_type"] == "audio_plan")
        first, second = audio_plan["narration_segments"]
        assert first["speech"] == "planned" and first["measured_duration_seconds"] > 0
        assert second["speech"] == "absent" and "measured_duration_seconds" not in second
        preview = next(item for item in final_run["creative_artifacts"] if item["artifact_type"] == "production_preview")
        assert preview["payload"]["technical_qa_passed"]
        assert preview["payload"]["width"] == 540
        movie = client.get(f"/api/v1/videos/{job_id}/creative-artifacts/{preview['id']}/preview", headers={"Range": "bytes=0-127"})
        assert movie.status_code == 206
        assert movie.headers["content-type"] == "video/mp4"
        assert b"ftyp" in movie.content

    # Secret isolation check: API key must never appear anywhere in production-run payload
    assert "fixture-openai-key" not in json.dumps(final_run)
    director_run = next(ar for ar in final_run["agent_runs"] if ar["node_name"] == "creative_director")
    manifest = director_run["context_manifest"]
    assert manifest["system_prompt"]["version"] == ("2.1.0" if fact_check_length_probe == "fiction" else "2.0.0")
    assert manifest["estimated_input_tokens"] > 0
    assert len(manifest["resolved_prompt_sha256"]) == 64

    # Tenant isolation check: another workspace cannot access this production run or creative artifact
    other_client = TestClient(app, base_url="http://127.0.0.1:5173")
    other_client.post(
        "/api/v1/auth/login",
        headers={"x-studio-request": "1"},
        json={"email": "other@lg.test", "password": "Very Secure Password 456", "workspace": other_slug},
    )
    assert other_client.get(f"/api/v1/videos/{job_id}/production-run").status_code == 404
    art_id = final_run["creative_artifacts"][0]["id"]
    assert other_client.get(f"/api/v1/videos/{job_id}/creative-artifacts/{art_id}").status_code == 404


def test_scene_parallel_selective_regeneration_editing_graph_and_bounded_critic(tmp_path: Path, monkeypatch):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Node + Playwright + FFmpeg required")

    monkeypatch.setenv("OPENAI_API_KEY", "fixture-openai-key")
    monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
    monkeypatch.setenv("STUDIO_ENCRYPTION_KEY", "a" * 32)
    conf = Config(data_dir=tmp_path, permit_http=True, environment_workspace="scene-ws")
    create_schema(conf)
    slug = bootstrap(conf, "Scene WS", "admin@scene.test", "Very Secure Password 789")
    coding_inputs: list[dict] = []
    _install_fixture_providers(monkeypatch, coding_inputs=coding_inputs)

    app = create_app(conf)
    client = TestClient(app, base_url="http://127.0.0.1:5173")
    client.post(
        "/api/v1/auth/login",
        headers={"x-studio-request": "1"},
        json={"email": "admin@scene.test", "password": "Very Secure Password 789", "workspace": slug},
    )
    proj = client.post(
        "/api/v1/projects",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
        json={"schema_version": "1.0.0", "name": "Scene Parallel Project"},
    ).json()["data"]

    create_res = client.post(
        "/api/v1/videos",
        headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
        json={
            "schema_version": "1.0.0",
            "entry_mode": "manual",
            "project_id": proj["id"],
            "topic": "Why do fireflies glow?",
            "genre": "science",
            "style_id": "motion_graphics",
            "language": "en",
            "target_duration_seconds": 12,
            "aspect_ratio": "9:16",
            "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
            "stage2": {"provider": "openai_agents", "model": "gpt-6-sol", "execution_mode": "hybrid"},
            "stage3": {"destination_account_ids": [], "approval_required": True},
            "generation": {"preset": "studio", "max_cost": 5.0, "review_creative_plan": False},
            "execution": {
                "workflow_engine": "langgraph_v1",
                "multi_agent_stage1": True,
                "scene_parallel": True,
                "creative_critic": False,
                "max_repair_cycles": 1,
            },
        },
    )
    job_id = create_res.json()["data"]["job_id"]
    worker = Worker(conf)
    assert worker.process_one() is True

    job_data = client.get(f"/api/v1/videos/{job_id}").json()["data"]
    assert job_data["status"] == "awaiting_review", job_data.get("error")
    assert [scene["end_seconds"] for scene in job_data["spec"]["scenes"]] == [5.0, 12.0]
    run_summary = client.get(f"/api/v1/videos/{job_id}/production-run").json()["data"]
    first_tasks = {(task["scene_id"], task["stage"]): task for task in run_summary["scene_tasks"]}
    assert len(first_tasks) == 6
    preview = next(a for a in run_summary["creative_artifacts"] if a["artifact_type"] == "production_preview")
    assert preview["payload"]["technical_qa_passed"]

    # Test selective scene regeneration endpoint + dependency closure
    scene_id = job_data["spec"]["scenes"][0]["id"]
    regen = client.post(
        f"/api/v1/videos/{job_id}/scenes/{scene_id}/regenerate",
        headers={"x-studio-request": "1"},
        json={"reason": "Improve scene 1 lighting"},
    )
    assert regen.status_code == 202, regen.text
    assert scene_id in regen.json()["data"]["invalidation"]["affected_scene_ids"]
    assert worker.process_one() is True
    revised_job = client.get(f"/api/v1/videos/{job_id}").json()["data"]
    assert revised_job["status"] == "awaiting_review", revised_job.get("error")
    assert revised_job["spec"] == job_data["spec"]
    revised_run = client.get(f"/api/v1/videos/{job_id}/production-run").json()["data"]
    revised_preview = next(a for a in revised_run["creative_artifacts"] if a["artifact_type"] == "production_preview")
    assert revised_preview["id"] != preview["id"]
    revised_tasks = {(task["scene_id"], task["stage"]): task for task in revised_run["scene_tasks"]}
    assert revised_run["run"]["id"] != run_summary["run"]["id"]
    assert revised_tasks[("scene-1", "coding")]["output_artifact_id"] != first_tasks[("scene-1", "coding")]["output_artifact_id"]
    assert revised_tasks[("scene-2", "coding")]["output_artifact_id"] == first_tasks[("scene-2", "coding")]["output_artifact_id"]
    assert revised_tasks[("scene-2", "render")]["render_sha256"] == first_tasks[("scene-2", "render")]["render_sha256"]
    assert [item["scene_id"] for item in revised_run["agent_runs"] if item["agent_id"] == "video_coder"] == [scene_id]
    assert len(coding_inputs) == 3
    assert "prior_project/src/scenes/scene.js" in coding_inputs[-1]

    # Test Editing Graph on canonical timeline created from the finished job
    with db(conf) as session:
        job_row = session.get(Job, job_id)
        timeline_doc = build_timeline_from_job(session, job_row)
    rev1 = client.post(
        "/api/v1/timelines",
        headers={"x-studio-request": "1"},
        json={"project_id": proj["id"], "job_id": job_id, "timeline": timeline_doc},
    )
    assert rev1.status_code == 201, rev1.text
    rev1_id = rev1.json()["data"]["id"]

    edit_graph_res = client.post(
        f"/api/v1/timelines/{rev1_id}/edit/graph",
        headers={"x-studio-request": "1"},
        json={"instruction": "Make the captions larger for mobile readability", "preview_only": True},
    )
    assert edit_graph_res.status_code == 201, edit_graph_res.text
    edit_payload = edit_graph_res.json()["data"]
    assert edit_payload["execution_route"] == "deterministic"
    assert edit_payload["revision"] is None
    assert edit_payload["edit"]["status"] == "planned"
    applied = client.post(
        f"/api/v1/edit-sessions/{edit_payload['edit']['id']}/execute",
        headers={"x-studio-request": "1"}, json={"expected_base_revision_id": rev1_id},
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["data"]["revision"]["version_number"] == 2
    assert applied.json()["data"]["revision"]["status"] == "rendered"

    # Bounded critic loop check: once repair_cycle == max_repair_cycles, critic cannot return 'revise'
    with db(conf) as session:
        job_row = session.get(Job, job_id)
        run_row = session.query(ProductionRun).filter_by(job_id=job_id).first()
    rt = AgentRuntime(conf, workspace_id=job_row.workspace_id, project_id=proj["id"], job_id=job_id, production_run_id=run_row.id)
    bible = CreativeBible(
        job_id=job_id, title="T", audience="A", purpose="P", main_message="M",
        tone="T", visual_language="V", narrative_approach="N", animation_style="mascot",
    )
    cont = ContinuityBible()
    sp = ShotPlan(fps=24, width=720, height=1280, total_frames=144, shots=[
        ShotSpec(shot_id="s1", scene_id=scene_id, start_frame=0, duration_frames=144, visual_direction="v", camera="c", composition="comp", animation="anim", transition="cut", caption_text="cap")
    ])
    _, report = run_film_critic(
        conf,
        runtime=rt,
        job=job_row,
        technical_qa={"passed": False, "errors": ["Simulated failure"], "publication_blockers": []},
        video_path=tmp_path / "missing.mp4",
        creative_bible=bible,
        continuity=cont,
        shot_plan=sp,
        model_policy={"critic": {"provider": "auto", "capabilities": {"vision": False}}},
        repair_cycle=1,
        max_repair_cycles=1,
        enable_multimodal=False,
    )
    assert report.overall_verdict == "human_review_required"
    assert len(report.objective_failures) >= 1
