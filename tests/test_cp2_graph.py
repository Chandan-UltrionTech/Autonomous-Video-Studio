"""W07/W08: graph 3.0.0 runs concepts -> independent critique -> selection -> screenplay -> technical consultation ->
runtime lock -> production -> AV evaluation -> fenced candidate selection -> delivery. Model and coding responses are
fixtures; DB, LangGraph checkpoints, rendering, QA and selection are real. Historical graph versions keep topology."""
import json
import zipfile
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from studio.agents.contracts import CP2_GRAPH_VERSION, GRAPH_VERSION, REGISTERED_GRAPH_VERSION
from studio.agents.graphs.production import build_production_graph
from studio.api import create_app
from studio.config import Config
from studio.db import AgentRun, CreativeArtifact, ProductionCandidate, ProductionRun, bootstrap, create_schema, db
from studio.media.sandbox_runner import dynamic_renderer_status
from studio.worker import Worker
from test_langgraph_multi_agent import _install_fixture_providers

CONCEPTS = {"concepts": [
    {"id": "c1", "premise": "A firefly's light as a chemistry heist", "opening_event": "A tail flickers out mid-flight",
     "progression": "Lumi races to restart her glow", "visual_language": "macro bokeh, amber on teal",
     "payoff": "Cold light needs oxygen", "treatment": "character_journey", "required_assets": [],
     "techniques": ["parallax bokeh"], "risks": ["mascot cliche"], "estimated_cost_usd": 1.0,
     "factual_basis": "verified_evidence"},
    {"id": "c2", "premise": "Zoom into a light organ", "opening_event": "Camera dives through cuticle",
     "progression": "cells to molecules", "visual_language": "microscopic volumetric",
     "payoff": "luciferin meets oxygen", "treatment": "microscopic_journey", "required_assets": [],
     "techniques": ["depth layers"], "risks": ["abstract"], "estimated_cost_usd": 2.0,
     "factual_basis": "artistic_reconstruction"}]}
ASSESS = {"assessments": [
    {"concept_id": "c1", "hook": 3, "originality": 2, "payoff": 3, "evidence": 4, "feasibility": 4,
     "viewing_experience": 3, "strongest_objection": "Mascot rescue arcs are familiar."},
    {"concept_id": "c2", "hook": 4, "originality": 5, "payoff": 4, "evidence": 3, "feasibility": 3,
     "viewing_experience": 4, "strongest_objection": "Scale shifts may confuse."}]}
TECH = {"runtime": "web_canvas", "dependencies": [], "asset_feasibility": [], "preview_method": "frame stills",
        "risks": ["fill-rate"], "alternatives": ["2D layered parallax"],
        "challenges_to_brief": ["Open on motion, not a title card."], "estimated_compute_minutes": 3}


def _wrap(monkeypatch, prompts):
    from test_cp2_workspace_managed import FakeOpenAI

    previous = httpx.Client
    uploaded = FakeOpenAI()
    sequence = 1

    def handler(request):
        if request.url.host == "api.openai.com" and request.url.path == "/v1/responses":
            payload = json.loads(request.content)
            props = payload["text"]["format"]["schema"]["properties"]
            text = json.dumps(payload["input"])
            prompts.append(text)
            out = CONCEPTS if "concepts" in props else ASSESS if "assessments" in props else TECH if "asset_feasibility" in props else None
            if out is not None:
                return httpx.Response(200, json={"status": "completed", "model": payload["model"],
                                                 "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(out)}]}],
                                                 "usage": {"input_tokens": 200, "output_tokens": 120}})
        nonlocal sequence
        path = request.url.path
        if path == "/v1/files":
            return uploaded(request)
        if path == "/v1/agents/sessions":
            if request.method == "GET":
                return httpx.Response(200, json={"data": []})
            sequence = 1
            import base64
            body = json.loads(request.content)
            for entry in body["environment"]["files"]:
                entry["data"] = base64.b64encode(uploaded.files[entry["file_id"]]).decode()
                entry["path"] = entry["path"].replace("/workspace/inputs/", "/workspace/job-input/")
            request = httpx.Request("POST", request.url, json=body)
        if path.endswith("/events"):
            sequence += 1
            return httpx.Response(200, json={})
        if path.endswith("/art_preview/content"):
            return httpx.Response(200, content=b"fixture preview")
        with previous() as inner:
            response = inner._transport.handle_request(request)
            if path.endswith(("/turns", "/artifacts")):
                data = response.json()
                if path.endswith("/turns"):
                    data["data"][0]["id"] = f"turn_{sequence}"
                else:
                    data["data"].append({"id": "art_preview", "path": "/workspace/outputs/preview.jpg"})
                    for item in data["data"]:
                        item["turn_id"] = f"turn_{sequence}"
                        item["path"] = item["path"].replace("/outputs/", f"/outputs/turn-{sequence}/")
                return httpx.Response(200, json=data)
            return response

    real = httpx.Client.__wrapped__ if hasattr(httpx.Client, "__wrapped__") else None
    monkeypatch.setattr(httpx, "Client", lambda **kw: (real or _REAL)(transport=httpx.MockTransport(handler), **kw))


_REAL = httpx.Client


def test_graph_versions_are_distinct_and_legacy_topology_frozen():
    conf = Config()
    legacy = set(build_production_graph(conf).get_graph().nodes)
    v3 = set(build_production_graph(conf, graph_version=CP2_GRAPH_VERSION).get_graph().nodes)
    assert {"concept_development", "technical_consult", "experiment", "av_evaluation"} <= v3 - legacy
    assert legacy == set(build_production_graph(conf, graph_version=GRAPH_VERSION).get_graph().nodes)
    assert CP2_GRAPH_VERSION not in {GRAPH_VERSION, REGISTERED_GRAPH_VERSION, "1.0", "1.0.0", "1.1.0"}


def _interrupt_assembly(conf, ready):
    import socket
    import time

    from studio import spending
    from studio.agents.graphs import cp2_nodes

    def stop(*args, **kwargs):
        assert any("SELECTED CONCEPT" in p and "Zoom into a light organ" in p for p in prompts)
        ready.set()
        time.sleep(180)

    def deny(*args, **kwargs):
        raise AssertionError("Fixture worker attempted an external connection")

    prompts = []
    with pytest.MonkeyPatch.context() as m:
        m.setattr(socket.socket, "connect", deny)
        m.setattr(spending, "no_spend", lambda: False)
        _install_fixture_providers(m)
        _wrap(m, prompts)
        m.setattr(cp2_nodes, "restore_best_for_final", stop)
        assert Worker(conf).process_one()


@pytest.mark.parametrize("mode", ["manim", "remotion", "native", "autonomous", "compound", "webgl", "director", "worse_repair", "faults", "kill"])
def test_cp2_graph_end_to_end(tmp_path, monkeypatch, mode):
    if not dynamic_renderer_status()["web_canvas_ready"]:
        pytest.skip("Node + Playwright + FFmpeg required")
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-openai-key")
    monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
    monkeypatch.setenv("STUDIO_ENCRYPTION_KEY", "a" * 32)
    conf = Config(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path.as_posix()}/studio.db",
                  permit_http=True, environment_workspace="cp2-studio", lease_seconds=9 if mode == "kill" else 180)
    create_schema(conf)
    slug = bootstrap(conf, "CP2 Studio", "admin@cp2.test", "Very Secure Password 123")
    mounts = []
    _install_fixture_providers(monkeypatch, coding_inputs=mounts)
    motion_case = mode in {"manim", "remotion"}
    repair_case = motion_case or mode == "worse_repair"
    if motion_case:
        import os

        import test_langgraph_multi_agent as fixture
        from studio.agents.specialists import screenwriter
        from studio.media import motion
        from studio.runtime_adapters import ADAPTERS
        from test_cp2_runtimes import SCENE

        monkeypatch.setattr(screenwriter, "narration_plan", lambda duration, previous: [
            {"id": "scene-1", "start_seconds": 0, "end_seconds": 5},
            {"id": "scene-2", "start_seconds": 5, "end_seconds": duration},
        ])
        adapter = ADAPTERS[mode]
        if not os.getenv(adapter.image_env):
            pytest.skip("Pinned offline motion image required")
        monkeypatch.delenv(ADAPTERS["remotion" if mode == "manim" else "manim"].image_env, raising=False)
        # Only these hard-coded test sources may use ordinary Desktop containers.
        if os.getenv("AVS_TEST_TRUSTED_RUNC") == "1":
            monkeypatch.setattr(motion, "isolated_runtime", lambda: "runc")
        elif motion.isolated_runtime() != "runsc":
            pytest.skip("Use runsc or opt in to the trusted fixture runtime")
        monkeypatch.setitem(TECH, "runtime", mode)
        original = fixture._manifest_for

        def motion_manifest(*args):
            data = json.loads(original(*args))
            data["runtime"].update(engine=mode, version=adapter.version, render_command=f"avs-{mode} GlowCycle")
            return json.dumps(data).encode()

        def motion_files(title):
            source = (b'import json\np=json.load(open("avs-render.json"))\nd=p["frames"]/p["fps"]\n'
                      + SCENE.replace(b"run_time=0.5", b"run_time=d/4").replace(b"run_time=1.0", b"run_time=d/2"))
            if mode == "remotion":
                source = b"""
import React from 'react';
import {Composition,registerRoot,useCurrentFrame,AbsoluteFill} from 'remotion';
import p from '../avs-render.json';
const Glow=()=> <AbsoluteFill style={{background:'#0f2233',justifyContent:'center',alignItems:'center'}}>
<div style={{background:'#ffd36e',width:140,height:140,borderRadius:100,
transform:'scale('+(1+0.6*Math.sin(useCurrentFrame()/10))+')'}}/></AbsoluteFill>;
registerRoot(()=> <Composition id="GlowCycle" component={Glow} width={p.width} height={p.height}
 fps={p.fps} durationInFrames={p.frames}/>);
"""
            unchanged = source.replace(b"#ffd36e", b"#56ca89")
            if title != "Glow 1":
                source = source.replace(b"#ffd36e", b"#f77161")
            entry = adapter.entrypoints[0]
            return {f"scenes/000/{entry}": source, f"scenes/001/{entry}": unchanged,
                    "avs-scenes.json": b'{"schema_version":"1.0.0","scene_ids":["scene-1","scene-2"]}'}

        monkeypatch.setattr(fixture, "_manifest_for", motion_manifest)
        monkeypatch.setattr(fixture, "_full_project_files", motion_files)
    extra = {"required_runtime": mode} if mode in {"manim", "remotion"} else {}
    if mode == "webgl":
        extra["required_runtime"] = "webgl_three_gsap"
        import test_langgraph_multi_agent as fixture
        from studio.runtime_adapters import ADAPTERS, browser_bundle

        from quality.prove_browser_libraries import HTML, MECHANISM

        if not ADAPTERS["webgl_three_gsap"].probe().available:
            pytest.skip("Set STUDIO_WEBGL_VENDOR_DIR to the reviewed bundle")
        monkeypatch.setitem(TECH, "runtime", "webgl_three_gsap")

        def with_webgl(*args, **kwargs):
            files = {name: mounts[-1][name] for name in browser_bundle()}
            return files | {"index.html": HTML, "src/mechanism.js": MECHANISM}

        monkeypatch.setattr(fixture, "_full_project_files", with_webgl)
    if mode in {"autonomous", "compound"}:
        import io

        import test_langgraph_multi_agent as fixture
        from studio.db import User
        from studio.production_assets import library
        from studio.production_assets.blobstore import store_from_config
        from studio.tools import gateway
        from test_cp2_assets import RIG, SVG, manifest, register_audio, sha, wav_bytes

        original_project = fixture._full_project_files

        def with_character(*args, **kwargs):
            files = original_project(*args, **kwargs)
            if mode == "compound":
                staged = {path.split("/")[-1]: data for path, data in mounts[-1].items()}
                files["design.svg"] = staged["design.svg"]
                files["rig.json"] = staged["rig.json"]
                files["audio/sfx.wav"] = staged["night.wav"]
                files["src/main.js"] = b"""
const rig = await (await fetch('./rig.json')).json();
const body = new Image();
body.src = './design.svg';
await body.decode();
const canvas = document.querySelector('canvas');
const ctx = canvas.getContext('2d');
window.__AVS_RENDER_FRAME__ = (frame,t,duration,w,h) => {
  canvas.width=w; canvas.height=h;
  const x = w*(0.5 + 0.29*Math.sin(t*1.42)), y = h*(0.5+0.18*Math.cos(t*2.1));
  const sky=ctx.createRadialGradient(x,y,2,x,y,h*0.74);
  sky.addColorStop(0,'#16464f'); sky.addColorStop(1,'#060e20');
  ctx.fillStyle=sky; ctx.fillRect(0,0,w,h);
  ctx.save(); ctx.translate(x,y); ctx.rotate(-0.48*Math.cos(t*1.42));
  for (const joint of rig.joints) {
    if (joint === 'body') continue;
    ctx.save(); ctx.scale(joint === 'wing_l' ? -1 : 1,1);
    ctx.rotate(0.65*Math.sin(t*23)); ctx.fillStyle='rgba(189,246,247,0.8)';
    ctx.beginPath(); ctx.ellipse(45,-20,50,15,-0.35,0,Math.PI*2); ctx.fill(); ctx.restore();
  }
  if (rig.joints.includes('body')) {
    ctx.shadowColor='#ffdc77'; ctx.shadowBlur=32+18*Math.sin(t*6);
    ctx.drawImage(body,-34,-32,68,68);
  }
  ctx.restore();
};
window.__AVS_READY__=true;
"""
                return files
            files["design.svg"] = SVG
            files["index.html"] = files["index.html"].replace(
                b"<canvas", b'<img src="./design.svg" style="position:absolute;width:96px"><canvas')
            return files

        monkeypatch.setattr(fixture, "_full_project_files", with_character)

        with db(conf, write=True) as session:
            user = session.scalar(select(User))
            asset = register_audio(session, store_from_config(conf), user.workspace_id, user.id, wav_bytes())
            character = library.register_version(session, store_from_config(conf), workspace_id=user.workspace_id,
                owner_id=user.id, manifest=manifest(components=[
                    {"path": "design.svg", "role": "geometry", "sha256": sha(SVG), "format": "svg"},
                    {"path": "rig.json", "role": "rig", "sha256": sha(RIG), "format": "json"}],
                    deps=[{"version_id": asset.id, "relationship": "audio"}]),
                files={"design.svg": io.BytesIO(SVG), "rig.json": io.BytesIO(RIG)})
            definition = gateway.register_definition(session, workspace_id=user.workspace_id, approved_by=user.id,
                definition={"provider": "mcp", "name": "mcp.lookup", "source": "https://tools.example/mcp",
                            "permissions": ["a" * 64], "classification": "read", "version": "1.0.0",
                            "input_schema": {"type": "object", "additionalProperties": False, "properties": {}}})
            extra = {"library_version_ids": [character.id], "mcp_tools": {definition.name: definition.schema_digest}}
    counts = {}
    if mode == "faults":
        from studio.agents.graphs import cp2_nodes, production
        from studio.agents.specialists import video_coder
        from studio.contracts import Error

        def interrupt_once(module, attribute):
            original = getattr(module, attribute)

            def wrapper(*args, **kwargs):
                counts[attribute] = counts.get(attribute, 0) + 1
                if counts[attribute] == 1:
                    raise Error("WORKER_INTERRUPTED", "Fixture interruption", 503, True)
                return original(*args, **kwargs)

            monkeypatch.setattr(module, attribute, wrapper)

        interrupt_once(video_coder, "render_authored_project")
        interrupt_once(production, "run_film_critic")
        interrupt_once(cp2_nodes, "restore_best_for_final")
    reviews = []
    if mode == "native":
        from studio.evaluation.av_provider import GeminiAVEvaluator

        monkeypatch.setenv("GEMINI_API_KEY", "fixture-gemini-key")
        extra["av_evaluator"] = {"provider": "gemini", "model": "gemini-3.5-flash-lite", "authorized": True}
        uploads, deleted, calls = [], [], []

        def evaluate(request):
            if request.method == "DELETE":
                deleted.append(request.url.path)
                return httpx.Response(200, json={})
            if request.url.path == "/upload/v1beta/files":
                return httpx.Response(200, headers={"x-goog-upload-url": "https://generativelanguage.googleapis.com/up"})
            if request.url.path == "/up":
                import hashlib

                content = request.read()
                if uploads:
                    assert content[:4] == b"RIFF" and content[8:12] == b"WAVE" and len(content) >= 5 * 192000
                uploads.append(hashlib.sha256(content).hexdigest())
                name = f"files/test{len(uploads)}"
                return httpx.Response(200, json={"file": {"name": name, "state": "ACTIVE",
                                     "uri": f"https://generativelanguage.googleapis.com/v1beta/{name}"}})
            assert request.url.path == "/v1beta/interactions"
            calls.append(json.loads(request.content)["input"][0]["type"])
            return httpx.Response(200, json={"output_text": json.dumps({"scores": {"motion": 4}, "findings": []}),
                                             "usage": {"total_tokens": 10}})

        def local_client(self, credentials):
            assert credentials["api_key"] == "fixture-gemini-key"
            return _REAL(base_url="https://generativelanguage.googleapis.com/v1beta/", transport=httpx.MockTransport(evaluate))

        monkeypatch.setattr(GeminiAVEvaluator, "_http", local_client)
    if repair_case:
        from studio.evaluation import av_provider
        from test_cp2_evaluation import _review

        def score(video_hash, *args):
            reviews.append(video_hash)
            return _review(video_hash, 4 if len(reviews) == 1 else 2, serious=1)
        monkeypatch.setattr(av_provider, "frame_fallback_review", score)
    prompts: list[str] = []
    _wrap(monkeypatch, prompts)
    client = TestClient(create_app(conf), base_url="http://127.0.0.1:5173")
    assert client.post("/api/v1/auth/login", headers={"x-studio-request": "1"},
                       json={"email": "admin@cp2.test", "password": "Very Secure Password 123", "workspace": slug}).status_code == 200
    proj = client.post("/api/v1/projects", headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
                       json={"schema_version": "1.0.0", "name": "Glow"}).json()["data"]
    created = client.post("/api/v1/videos", headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex}, json={
        "schema_version": "1.0.0", "entry_mode": "manual", "project_id": proj["id"], "topic": "Why do fireflies glow?",
        "genre": "science", "style_id": "mascot", "language": "en", "target_duration_seconds": 8 if motion_case else 6, "aspect_ratio": "16:9" if mode == "remotion" else "9:16",
        "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
        "stage2": {"provider": "openai_agents", "model": "gpt-6-sol", "execution_mode": "hybrid"},
        "stage3": {"destination_account_ids": [], "approval_required": True},
        "generation": {"preset": "fast", "max_cost": 5.0, "review_creative_plan": False},
        "execution": {"workflow_engine": "langgraph_v1", "multi_agent_stage1": True, "graph_version": "3.0.0",
                      "quality_preset": "balanced", "mode": "director" if mode == "director" else "autonomous",
                      **extra, "max_repair_cycles": int(repair_case)}})
    assert created.status_code == 202, created.text
    job_id = created.json()["data"]["job_id"]
    if mode == "kill":
        import multiprocessing
        import time

        from studio.db import Job

        ctx = multiprocessing.get_context("spawn")
        ready = ctx.Event()
        process = ctx.Process(target=_interrupt_assembly, args=(conf, ready))
        process.start()
        try:
            deadline = time.monotonic() + 150
            while not ready.wait(0.5):
                assert process.is_alive() and time.monotonic() < deadline, "Did not reach final assembly"
        finally:
            if process.is_alive():
                process.kill()
            process.join(10)
        assert process.exitcode and not Worker(conf).process_one()
        with db(conf) as s:
            assert s.get(Job, job_id).lease_owner
            assert len(s.scalars(select(ProductionCandidate)).all()) == 1
        time.sleep(conf.lease_seconds + 1)
    for _ in range(5):
        if not Worker(conf).process_one():
            break
        if mode == "faults":
            from studio.db import Job, now

            with db(conf, write=True) as s:
                row = s.get(Job, job_id)
                if row.status == "awaiting_review":
                    break
                assert row.error["code"] == "WORKER_INTERRUPTED", row.error
                row.next_at = now()
    job = client.get(f"/api/v1/videos/{job_id}").json()["data"]
    if mode == "director":
        assert job["status"] == "awaiting_plan_review", job.get("error")
        cp = job["applied"]["cp2"]
        response = client.post(f"/api/v1/videos/{job_id}/concept-choice",
                               headers={"x-studio-request": "1", "Idempotency-Key": uuid4().hex},
                               json={"concept_id": "c2", "choices_sha256": cp["choices_sha256"]})
        assert response.status_code == 200, response.text
        for _ in range(4):
            if not Worker(conf).process_one():
                break
        job = client.get(f"/api/v1/videos/{job_id}").json()["data"]
    assert job["status"] == "awaiting_review", job.get("error")
    if mode in {"webgl", "worse_repair"}:
        from io import BytesIO

        selected = job["versions"][0]
        exported = client.get(f"/api/v1/videos/{job_id}/versions/{selected['id']}/evidence")
        assert exported.status_code == 200
        with zipfile.ZipFile(BytesIO(exported.content)) as package:
            evidence = json.loads(package.read("evidence.json"))
            assert evidence["schema_version"] == "1.1.0"
            snapshot = evidence["execution_snapshot"]
            assert snapshot["runs"] and snapshot["turns"]
            assert {turn["session_id"] for turn in snapshot["turns"]} <= {r["id"] for r in snapshot["sessions"]}
            assert all("review_qa.json" in c["review_files"] for c in snapshot["candidates"])
            if mode == "worse_repair":
                rejected = next(c for c in snapshot["candidates"] if c["disposition"] == "rejected")
                assert rejected["repair_targets"][0]["candidate_sha256"] == selected["sha256"]
                assert rejected["selection_reason"] == "improvement_below_threshold"
                assert sorted(c["disposition"] for c in snapshot["candidates"]) == ["rejected", "selected"]
        assert any(c["video_sha256"] == selected["sha256"] and c["evaluations"] for c in snapshot["candidates"])
        assert snapshot["sessions"] and not snapshot["publications"]
        assert "video_storage_key" not in json.dumps(snapshot)
    with db(conf) as s:
        run = s.scalar(select(ProductionRun).where(ProductionRun.job_id == job_id))
        assert run.graph_version == "3.0.0"
        import hashlib

        from test_langgraph_multi_agent import _full_project_files

        if motion_case:
            assert len(set(reviews)) == 2
            assert job["versions"][0]["qa"]["motion_render"]["identity"] == "GlowCycle"
        else:
            html_hash = hashlib.sha256(_full_project_files()["index.html"]).hexdigest()
            assert html_hash in job["versions"][0]["qa"]["browser_read_sha256"]
        if mode == "webgl":
            scripts = {hashlib.sha256(data).hexdigest() for path, data in browser_bundle().items()
                       if path.endswith(".js")}
            assert len(scripts) == 3
            assert scripts.issubset(job["versions"][0]["qa"]["browser_read_sha256"])
        if mode in {"autonomous", "compound"}:
            from studio.db import ArtifactTransfer, Job

            assert s.get(Job, job_id).applied["cp2_policy"]["tools"] == extra["mcp_tools"]
            transfer = s.scalar(select(ArtifactTransfer).where(ArtifactTransfer.library_version_id == asset.id))
            assert transfer.size_bytes > 384 * 1024
            parts = {t.source_sha256: t.consumed_evidence for t in s.scalars(select(ArtifactTransfer).where(
                ArtifactTransfer.library_version_id == character.id))}
            assert parts[sha(SVG)]["browser_resource_read"] == sha(SVG)
            if mode == "compound":
                assert parts[sha(RIG)]["browser_resource_read"] == sha(RIG)
                assert transfer.consumed_evidence["stem"]["sha256"] == sha(wav_bytes())
                assert transfer.consumed_evidence["stem"]["samples"] == 240000
            else:
                assert not parts[sha(RIG)] and not transfer.consumed_evidence
        if mode in {"faults", "kill"}:
            from studio.db import BudgetReservation, WorkspaceSession, WorkspaceTurn

            if mode == "faults":
                assert counts == {"render_authored_project": 2, "run_film_critic": 2, "restore_best_for_final": 2}
            else:
                assert not mounts and not prompts
            assert len(s.scalars(select(WorkspaceSession)).all()) == 1
            assert len(s.scalars(select(WorkspaceTurn)).all()) == 2
            reservation = s.scalar(select(BudgetReservation).where(BudgetReservation.job_id == job_id))
            assert reservation.settled_micro_usd <= reservation.reserved_micro_usd
            assert len(job["versions"]) == 1
        nodes = {(a.agent_id, a.node_name) for a in s.scalars(select(AgentRun).where(AgentRun.production_run_id == run.id))}
        assert {("director", "concepts"), ("critic", "concept_review"), ("video_coder", "technical_consult")} <= nodes
        types = {a.artifact_type for a in s.scalars(select(CreativeArtifact).where(CreativeArtifact.production_run_id == run.id))}
        assert {"concept_candidates", "concept_review", "concept_selection", "production_runtime_plan"} <= types
        candidates = s.scalars(select(ProductionCandidate).where(ProductionCandidate.production_run_id == run.id)).all()
        if motion_case:
            previews = s.scalars(select(CreativeArtifact).where(
                CreativeArtifact.production_run_id == run.id, CreativeArtifact.artifact_type == "production_preview")).all()
            assert len(previews) == 2
            assert all(p.payload["technical_qa_passed"] and p.payload["engine"] == mode for p in previews)
            assert len({p.payload["video_sha256"] for p in previews}) == 2
            assert {p.payload["motion_render"]["image"] for p in previews} == {os.getenv(adapter.image_env)}
            assert "production_preview" in types
            assert all(c.runtime == mode for c in candidates)
            assert [[cut["reused"] for cut in p.payload["motion_render"]["scenes"]]
                    for p in sorted(previews, key=lambda p: p.created_at)] == [[False, False], [False, True]]
            cuts = [json.loads((Path(c.video_storage_key) / "qa.json").read_bytes())["motion_render"]["scenes"]
                    for c in sorted(candidates, key=lambda c: c.iteration)]
            assert [[r["reused"] for r in pair] for pair in cuts] == [[False, False], [False, True]]
            for candidate, pair in zip(sorted(candidates, key=lambda c: c.iteration), cuts, strict=True):
                assert candidate.scene_hashes == {r["scene_id"]: r["visual_sha256"] for r in pair}
            assert cuts[0][1]["visual_sha256"] == cuts[1][1]["visual_sha256"]
            assert cuts[0][0]["visual_sha256"] != cuts[1][0]["visual_sha256"]
            assert mounts and all(f"AVS hybrid {mode}" in files["STARTER_RUNTIME.md"].decode() for files in mounts)
        if repair_case:
            assert len(reviews) == 2
            assert sorted(c.disposition for c in candidates) == ["rejected", "selected"]
            assert job["versions"][0]["sha256"] == reviews[0]
            assert job["applied"]["cp2"]["last_selection"] == "improvement_below_threshold"
        else:
            assert [c.disposition for c in candidates] == ["selected"]
        from studio.db import Job
        applied = s.get(Job, job_id).applied["cp2"]
    if mode == "worse_repair":
        from studio.agents.graphs.cp2_nodes import restore_best_for_final
        from studio.contracts import Error

        chosen = next(c for c in candidates if c.disposition == "selected")
        replay = Path(chosen.video_storage_key) / "project.zip"
        original = replay.read_bytes()
        try:
            replay.write_bytes(original + b"tampered")
            with pytest.raises(Error, match="artifacts changed"):
                restore_best_for_final(conf, job_id, run.id, lambda _: None)
        finally:
            replay.write_bytes(original)
    # The independent critic preferred the microscopic journey; selection followed the evidence, not the first draft.
    if repair_case:
        patch = applied["candidates"][applied["best_candidate_id"]]["repair_plan"][0]
        assert patch["job_id"] == job_id and patch["candidate_sha256"] == reviews[0]
        assert patch["scene_ids"] and patch["window"] == [1, 2]
    assert applied["selected_concept"]["id"] == "c2"
    assert applied["committed_runtime"]["runtime"] == (mode if motion_case else "webgl_three_gsap" if mode == "webgl" else "web_canvas")
    assert applied["evaluation_coverage"]["full_av_review"] is (repair_case or mode == "native")
    if mode == "native":
        assert uploads[0] == job["versions"][0]["sha256"]
        assert calls.count("video") > 1 and calls.count("audio") == 1
        assert deleted == ["/v1beta/files/test1", "/v1beta/files/test2"]
        with db(conf) as session:
            from studio.db import BillableEvent, UploadCleanup

            journals = session.scalars(select(UploadCleanup).where(UploadCleanup.job_id == job_id)).all()
            assert [r.state for r in journals if r.provider == "gemini"] == ["deleted", "deleted"]
            assert any(r.provider == "openai_agents" and r.resource for r in journals)
            receipt = session.scalar(select(BillableEvent).where(BillableEvent.stage == "av_evaluation"))
            assert receipt.state == "completed" and receipt.cost_basis == "forecast"
            assert receipt.usage_metrics["candidate_sha256"] == uploads[0]
    if mode != "kill":
        assert any("SELECTED CONCEPT" in p and "Zoom into a light organ" in p for p in prompts)
    assert not any("estimated_cost_usd" in p for p in prompts if "independent critic" in p)


def test_prototype_restarts_at_durable_state_and_respects_reserve(tmp_path):
    from cp2_helpers import make_job
    from studio.agents.graphs.cp2_nodes import experiment
    from studio.db import Experiment, Job, User, Workspace, uid

    conf = Config(data_dir=tmp_path, database_url=f"sqlite:///{(tmp_path / 'prototype.db').as_posix()}")
    create_schema(conf)
    bootstrap(conf, "Experiment Studio", "test@example.org", "correct horse battery")
    with db(conf, write=True) as session:
        ws = session.scalar(select(Workspace)).id
        job = make_job(session, ws, session.scalar(select(User)).id)
        job.config = {"execution": {"quality_preset": "studio", "reserve_for_final_render_usd": 2}}
        job.applied = {"cp2": {"selected_concept": {"id": "x", "opening_event": "An unusually long caption " * 6}}}
        job.reserved = 2
        run = ProductionRun(id=uid(), workspace_id=ws, job_id=job.id, graph_name="creative_production",
                            graph_version="3.0.0", thread_id=uid(), status="running")
        session.add(run)
    state = {"job_id": job.id, "production_run_id": run.id}

    def load(identifier):
        with db(conf) as session:
            return session.get(Job, identifier)

    def execute(lease=lambda row: None):
        return experiment(conf, state, load_job=load, lease_check=lease)["current_stage"]

    assert execute() == "prototype_skipped"
    with db(conf, write=True) as session:
        assert session.scalar(select(Experiment)) is None
        session.get(Job, job.id).reserved = 3
    checks = []

    def crash(row):
        checks.append(row.id)
        if len(checks) == 4:
            raise RuntimeError("worker restart")

    with pytest.raises(RuntimeError):
        execute(crash)
    with db(conf) as session:
        assert session.scalar(select(Experiment)).status == "RUNNING"
    assert execute() == execute() == "prototype_complete"
    with db(conf) as session:
        record, = session.scalars(select(Experiment)).all()
        assert record.status == "REJECTED" and record.cost_usd == 0
        assert record.evaluation_refs == [{"fits_two_lines": False}]


@pytest.mark.parametrize("edit", [False, True], ids=["restart", "narration"])
def test_l1_managed_worker(tmp_path, monkeypatch, edit):
    import subprocess

    from studio.agents.services import scene_scheduler
    from studio.agents.specialists import screenwriter
    from studio.contracts import Error, canonical
    from studio.cuts import create_cut_source, render_cut
    from studio.db import Artifact, DeliveryVariant, Job, Version, now, uid
    from studio.workspace import production
    from test_preview_and_repair_routing import _scene_bundle

    from tests.campaign_fixture import L1_CHAPTERS

    monkeypatch.setenv("STUDIO_ENABLE_LONG_PROGRAMS", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-openai-key")
    monkeypatch.setenv("STUDIO_LOCAL_HTTP", "1")
    monkeypatch.setenv("STUDIO_ENCRYPTION_KEY", "a"*32)
    conf = Config(data_dir=tmp_path, database_url=f"sqlite:///{tmp_path.as_posix()}/studio.db",
                  permit_http=True, environment_workspace="cp2-studio", lease_seconds=600)
    create_schema(conf)
    slug = bootstrap(conf, "CP2 Studio", "admin@cp2.test", "Very Secure Password 123")
    _install_fixture_providers(monkeypatch, l1_labels=[c[1] for c in L1_CHAPTERS])
    _wrap(monkeypatch, [])
    monkeypatch.setattr(screenwriter, "narration_plan", lambda duration, previous: [
        {"id": f"scene-{i}", "start_seconds": start/1000, "end_seconds": end/1000}
        for i, (_, _, start, end, _, _) in enumerate(L1_CHAPTERS, 1)])
    calls, renders, failures = [], [], []

    def workspace(conf, rt, job, ref, provider, creds, inputs, model, *, chapter_attempt):
        scene, = inputs["spec"]["scenes"]
        assert scene["start_seconds"] == 0 and inputs["spec"]["duration_target_seconds"] <= 180
        calls.append(scene["id"])
        settings = inputs["settings"]
        archive, manifest = _scene_bundle(job.id, chapter_attempt, settings["video_spec_sha256"],
                                          settings["director_brief_sha256"], label=scene["narration"])
        return manifest["remote_session_id"], {"usage": {}}, {
            "project.zip": archive, "production-manifest.json": canonical(manifest)}

    def fixture_renderer(project, manifest, options, duration, audio, out):
        if len(renders) >= 3 and not failures:
            failures.append(True)
            raise Error("WORKER_INTERRUPTED", "After three chapters", 503, True)
        if failures and not resumed:
            raise Error("WORKER_INTERRUPTED", "Awaiting restart", 503, True)
        renders.append(duration)
        path = out/"visual.mp4"
        size = f"{options['width']}x{options['height']}"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                        f"testsrc2=s={size}:r={options['fps']}:d={duration},hue=h={int(duration)}",
                        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)], check=True)
        return path

    resumed = False
    monkeypatch.setattr(production, "produce", workspace)
    monkeypatch.setattr(scene_scheduler, "_render_web_canvas", fixture_renderer)
    client = TestClient(create_app(conf), base_url="http://127.0.0.1:5173")
    headers = {"x-studio-request": "1", "Idempotency-Key": uuid4().hex}
    assert client.post("/api/v1/auth/login", headers=headers, json={"email": "admin@cp2.test",
                       "password": "Very Secure Password 123", "workspace": slug}).status_code == 200
    project = client.post("/api/v1/projects", headers=headers, json={"name": "L1"}).json()["data"]
    created = client.post("/api/v1/videos", headers=headers | {"Idempotency-Key": uuid4().hex}, json={
        "project_id": project["id"], "topic": "How to pick your first AI project",
        "genre": "science", "style_id": "mascot", "language": "en", "target_duration_seconds": 390,
        "aspect_ratio": "16:9", "production_profile": {"kind": "long"},
        "stage1": {"provider": "openai", "model": "gpt-5.4-mini"},
        "stage2": {"provider": "openai_agents", "model": "gpt-6-sol", "execution_mode": "hybrid"},
        "stage3": {"destination_account_ids": [], "approval_required": True},
        "generation": {"preset": "fast", "max_cost": 5.0, "review_creative_plan": False},
        "execution": {"workflow_engine": "langgraph_v1", "multi_agent_stage1": True, "graph_version": "3.0.0",
                      "quality_preset": "balanced", "mode": "autonomous", "max_repair_cycles": int(edit)}})
    assert created.status_code == 202, created.text
    jid = created.json()["data"]["job_id"]
    assert Worker(conf).process_one()
    with db(conf, write=True) as session:
        job = session.get(Job, jid)
        assert job.error and job.error["code"] == "WORKER_INTERRUPTED", (job.status, job.error)
        assert len(renders) == 3 and not job.active_version_id
        if edit:
            # Model a new draft attempt before any immutable version has been promoted.
            scenes = list(job.spec["scenes"])
            scenes[1] = scenes[1] | {"narration": "List your repeatable workflows", "caption_text": "List workflows"}
            job.spec = job.spec | {"scenes": scenes}
            job.attempt_ref = uid()
        job.next_at = now()
    resumed = True
    assert Worker(conf).process_one()
    with db(conf, write=True) as session:
        job = session.get(Job, jid)
        assert job.status == "awaiting_review", (job.status, job.error)
        assert job.active_version_id
        # An independent critique can request a targeted repair after the resumed preview.
        repairs = job.applied.get("last_source_repair_plan", {}).get("target_scene_ids", [])
        assert repairs in ([], ["scene-5"]) and (edit or not repairs)
        assert sorted(calls[:6]) + calls[6:] == [f"scene-{i}" for i in range(1, 7)] + (["scene-2"] if edit else []) + repairs
        assert renders == [30, 60, 120] + ([60] if edit else []) + [90, 60, 30] + [60] * len(repairs)
        assert calls.count("scene-2") == 1 + int(edit)
        parent = session.get(Version, job.active_version_id)
        assert parent.qa["passed"] and float(parent.qa["ffprobe"]["format"]["duration"]) == pytest.approx(390, abs=.05)
        assert {"video", "captions", "agent_project", "project", "program_plan"} <= {
            a.kind for a in session.query(Artifact).filter_by(version_id=parent.id)}
        children = set()
        for start in (90_000, 210_000):
            draft = create_cut_source(session, workspace_id=job.workspace_id, parent_version_id=parent.id,
                                      child_version_id=uid(), parent_sha256=parent.sha256,
                                      source_ranges=[{"start_ms": start, "end_ms": start+45000}],
                                      crop_spec={"mode": "reflow_table"},
                                      cta_text="Save this example.",
                                      caption_decisions={"mode": "burn_in", "cues": [
                                          {"start_ms": 0, "end_ms": 3000, "text": "Offline chapter"}
                                      ]})
            child = render_cut(conf, session, draft, parent, job, job.user_id)
            version = session.get(Version, child.active_version_id)
            assert version.qa["passed"], version.qa["errors"]
            assert child.status == "awaiting_review"
            children.add(version.sha256)
            assert session.query(DeliveryVariant).filter_by(job_id=child.id).one().media_sha256 == version.sha256
        assert len(children) == 2 and job.active_version_id == parent.id
        exports = [(a.id, a.sha256) for a in session.query(Artifact)
                   if a.kind == "video" and a.sha256 in children | {parent.sha256}]
    assert len(exports) == 3
    import hashlib

    for artifact_id, expected in exports:
        download = client.get(f"/api/v1/artifacts/{artifact_id}?download=true")
        assert download.status_code == 200 and "attachment" in download.headers["content-disposition"]
        assert hashlib.sha256(download.content).hexdigest() == expected
