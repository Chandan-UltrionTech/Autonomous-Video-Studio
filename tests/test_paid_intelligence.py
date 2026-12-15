from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from studio.api import create_app
from studio.config import Config
from studio.contracts import digest
from studio.db import (
    BudgetReservation,
    IntelligenceOperation,
    Job,
    MediaAsset,
    ProviderOperation,
    Workspace,
    bootstrap,
    create_schema,
    db,
)
from studio.finance import workspace_budget_exposure
from studio.paid_intelligence import process_paid_intelligence
from studio.providers import ProviderError

PATH = "/api/v1/intelligence/operations"
HEADERS = {"X-Studio-Request": "1"}
BODY = {
    "prompt": "Write a director brief.",
    "expected_behavior": "Each shot includes frame timings.",
    "ceiling_micro_usd": 10_000,
    "authorize_spend": True,
}


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "isolated-fixture-key")
    conf = Config(data_dir=tmp_path, database_url="", permit_http=True, environment_workspace="paid-studio")
    create_schema(conf)
    password = "Long fixture password!"
    bootstrap(conf, "Paid Studio", "paid@example.test", password)
    bootstrap(conf, "Other Studio", "other@example.test", password)
    app = create_app(conf)
    with TestClient(app) as client, TestClient(app) as other:
        for browser, slug in [(client, "paid"), (other, "other")]:
            response = browser.post("/api/v1/auth/login", headers=HEADERS, json={
                "workspace": f"{slug}-studio", "email": f"{slug}@example.test", "password": password,
            })
            assert response.status_code == 200
        yield conf, client, other


def _queue(client, body=BODY, key=None):
    return client.post(PATH, headers=HEADERS | {"Idempotency-Key": key or uuid4().hex}, json=body)


def test_paid_operation_authorization_scope_and_settlement(studio, monkeypatch):
    conf, client, other = studio
    assert _queue(client, BODY | {"authorize_spend": False}).status_code == 422
    assert _queue(client, BODY | {"ceiling_micro_usd": 1}).status_code == 402
    queued = _queue(client, key="once")
    assert queued.status_code == 202, queued.text
    operation = queued.json()["data"]
    assert _queue(client, key="once").json()["data"]["id"] == operation["id"]
    assert _queue(client, BODY | {"prompt": "Different"}, key="once").status_code == 409
    assert other.get(f"{PATH}/{operation['id']}").status_code == 404
    with db(conf) as session:
        reservation = session.get(BudgetReservation, operation["reservation_id"])
        workspace_id = reservation.workspace_id
        assert workspace_budget_exposure(session, workspace_id) == 10_000
        assert session.scalar(select(func.count(Job.id))) == 0

    def evaluate(provider, credentials, model, prompt, schema, settings):
        assert provider == "openai" and settings["service_tier"] == "default"
        assert "Write a director brief." in prompt
        with db(conf) as session:
            assert session.scalar(select(ProviderOperation)).state == "dispatching"
        return {"spec": {"verdict": "needs_revision", "findings": ["Specify frame timings."]}, "model": model,
                "usage": {"input_tokens": 100, "output_tokens": 50}, "request_id": "fixture-request"}

    monkeypatch.setattr("studio.paid_intelligence.generate_spec", evaluate)
    assert process_paid_intelligence(conf)
    assert not process_paid_intelligence(conf)
    result = client.get(f"{PATH}/{operation['id']}").json()["data"]
    assert result["status"] == "completed"
    assert result["cost_micro_usd"] == 300
    assert result["cost_basis"] == "observed_estimate"
    assert result["result"]["verdict"] == "needs_revision"
    with db(conf) as session:
        assert workspace_budget_exposure(session, workspace_id) == 300
        assert session.get(BudgetReservation, operation["reservation_id"]).released_micro_usd == 9700


def test_ambiguous_dispatch_keeps_hold_and_invoice_reconciles_without_resubmission(studio, monkeypatch):
    conf, client, _ = studio
    operation = _queue(client).json()["data"]
    calls = []

    def unknown(*args):
        calls.append(1)
        raise ProviderError("Fixture ambiguity.", "REMOTE_SUBMISSION_UNKNOWN")

    monkeypatch.setattr("studio.paid_intelligence.generate_spec", unknown)
    assert process_paid_intelligence(conf)
    assert not process_paid_intelligence(conf)
    assert calls == [1]
    url = f"{PATH}/{operation['id']}"
    pending = client.get(url).json()["data"]
    assert pending["status"] == "reconciliation_required"
    assert pending["cost_micro_usd"] is None
    assert client.post(f"{url}/cancel", headers=HEADERS).json()["data"]["status"] == "reconciliation_required"
    with db(conf) as session:
        hold = session.get(BudgetReservation, operation["reservation_id"])
        workspace_id = hold.workspace_id
        assert hold.status == "active"
        assert workspace_budget_exposure(session, workspace_id) == 10_000

    invoice = f"/api/v1/operations/billable-events/{pending['billable_event_id']}/reconcile"
    for _ in range(2):
        response = client.post(invoice, headers=HEADERS, json={"invoice_ref": "fixture-invoice", "actual_cost_usd": 0.0004})
        assert response.status_code == 200, response.text
    result = client.get(url).json()["data"]
    assert result["status"] == "cancelled"
    assert result["cost_micro_usd"] == 400
    with db(conf) as session:
        assert workspace_budget_exposure(session, workspace_id) == 400


def test_cancel_and_workspace_pause_release_only_undispatched_holds(studio):
    conf, client, _ = studio
    queued = _queue(client).json()["data"]
    response = client.post(f"{PATH}/{queued['id']}/cancel", headers=HEADERS)
    assert response.json()["data"]["status"] == "cancelled"
    assert not process_paid_intelligence(conf)
    pending = _queue(client).json()["data"]
    with db(conf, write=True) as session:
        hold = session.get(BudgetReservation, pending["reservation_id"])
        workspace = session.get(Workspace, hold.workspace_id)
        workspace.settings = workspace.settings | {"paused": True}
    assert process_paid_intelligence(conf)
    failed = client.get(f"{PATH}/{pending['id']}").json()["data"]
    assert failed["status"] == "failed"
    with db(conf) as session:
        assert session.scalar(select(func.count(ProviderOperation.id))) == 0
        assert session.get(BudgetReservation, pending["reservation_id"]).status == "released"


def test_skill_evaluation_binds_exact_version_without_approving_it(studio, monkeypatch):
    conf, client, _ = studio
    skill = client.post("/api/v1/skills", headers=HEADERS, json={
        "slug": "shot-clarity", "description": "Shot clarity test", "instructions": "Use crisp compositions.",
    }).json()["data"]
    version = skill["active_version"]
    captured = []

    def evaluate(provider, credentials, model, prompt, schema, settings):
        captured.append(prompt)
        return {"spec": {"verdict": "ready", "findings": ["The intent is legible."]}, "model": model,
                "usage": {"input_tokens": 100, "output_tokens": 50}}

    monkeypatch.setattr("studio.paid_intelligence.generate_spec", evaluate)
    body = {
        "operation_type": "skill_evaluation", "skill_package_id": skill["id"], "skill_version_id": version["id"],
        "expected_behavior": "Keep strong compositions", "authorize_spend": True, "ceiling_micro_usd": 10_000,
    }
    queued = _queue(client, body)
    assert queued.status_code == 202, queued.text
    assert process_paid_intelligence(conf)
    assert "Use crisp compositions." in captured[0]
    library = client.get("/api/v1/skills/library").json()["data"]
    assert library["my_skills"][0]["active_version"]["approval_status"] == "pending_review"


def test_reference_analysis_requires_consent_and_persists_only_after_apply(studio, monkeypatch):
    conf, client, other = studio
    current = client.get("/api/v1/me").json()["data"]
    created = client.post("/api/v1/projects", headers=HEADERS | {"Idempotency-Key": "create-reference-project"},
                          json={"name": "Reference project"})
    assert created.status_code == 201, created.text
    project = created.json()["data"]
    asset_id = str(uuid4())
    with db(conf, write=True) as session:
        session.add(MediaAsset(
            id=asset_id, project_id=project["id"], user_id=current["id"], label="Still", source_type="upload",
            role="visual", rights="inspiration_only", source_sha256="1" * 64, sha256="2" * 64,
            size=200, mime="image/png", details={"width": 128, "height": 128},
        ))
    input_body = {
        "operation_type": "reference_analysis", "project_id": project["id"], "reference_asset_id": asset_id,
        "ceiling_micro_usd": 20_000, "authorize_spend": True,
    }
    assert _queue(client, input_body).status_code == 422
    options = input_body | {"authorize_reference_pixels": True}
    assert _queue(other, options).status_code == 404
    received = []
    sample = {"asset_id": asset_id, "image_url": "data:image/png;base64,fixture"}
    monkeypatch.setattr("studio.paid_intelligence.load_vision_images", lambda *_: [sample])

    def evaluate(provider, credentials, model, prompt, schema, settings):
        assert settings["vision_images"] == [sample]
        received.append(prompt)
        return {"spec": {
            "visual_language": "Single focal subject with strong contrast.", "editing": "Still composition.",
            "storytelling": "Subject introduction.", "audio_observations": "No audio.",
            "transferable_techniques": ["Leave negative space."], "limitations": ["Still frame."],
        }, "model": model, "usage": {"input_tokens": 120, "output_tokens": 50}}

    monkeypatch.setattr("studio.paid_intelligence.generate_spec", evaluate)
    queued = _queue(client, options)
    assert queued.status_code == 202, queued.text
    path = f"{PATH}/{queued.json()['data']['id']}"
    assert client.post(f"{path}/apply-reference", headers=HEADERS).status_code == 409
    assert process_paid_intelligence(conf)
    assert len(received) == 1
    history = f"/api/v1/projects/{project['id']}/media/{asset_id}/interpretations"
    assert client.get(history).json()["data"] == []
    for _ in range(2):
        response = client.post(f"{path}/apply-reference", headers=HEADERS)
        assert response.status_code == 200, response.text
    assert len(client.get(history).json()["data"]) == 1
    job = client.post("/api/v1/videos", headers=HEADERS | {"Idempotency-Key": "reference-reuse"}, json={
        "topic": "Reference-aware composition", "project_id": project["id"], "reference_asset_ids": [asset_id],
    })
    assert job.status_code == 202, job.text
    detail = client.get(f"/api/v1/videos/{job.json()['data']['job_id']}").json()["data"]
    reference = detail["applied"]["reference_observations"][0]
    assert reference["interpretation"]["semantic"]["transferable_techniques"] == ["Leave negative space."]


def test_idea_development_rejects_unsupplied_citation_but_settles_usage(studio, monkeypatch):
    conf, client, _ = studio
    actor = client.get("/api/v1/me").json()["data"]
    candidate = {"topic": "Lighthouse optics", "sources": [{"url": "https://example.org/lighthouse", "excerpt": "A lens focuses light."}]}
    with db(conf, write=True) as session:
        discovery = IntelligenceOperation(
            workspace_id=actor["workspace_id"], requested_by=actor["id"], operation_type="idea_discovery",
            idempotency_key="discovery-fixture", request_hash="0" * 64, payload={}, status="completed", result=[candidate],
        )
        session.add(discovery)
        session.flush()
        selection = {"operation_id": discovery.id, "candidate_id": digest(candidate)}

    def develop(provider, credentials, model, prompt, schema, settings):
        assert '"language": "es"' in prompt and "https://example.org/lighthouse" in prompt
        return {"spec": {"hook": "Una luz en la niebla.", "director_brief": "An animated visual brief for the factual anchor.",
                         "source_urls": ["https://example.net/invented"]}, "model": model,
                "usage": {"input_tokens": 100, "output_tokens": 50}}

    monkeypatch.setattr("studio.paid_intelligence.generate_spec", develop)
    queued = _queue(client, {"operation_type": "idea_development", "idea_selection": selection,
                             "idea_language": "es", "authorize_spend": True, "ceiling_micro_usd": 10_000})
    assert queued.status_code == 202, queued.text
    assert process_paid_intelligence(conf)
    result = client.get(f"{PATH}/{queued.json()['data']['id']}").json()["data"]
    assert result["status"] == "failed"
    assert result["error"]["code"] == "IDEA_SOURCE_UNVERIFIED"
    assert result["cost_micro_usd"] == 300
    assert result["result"] is None


def test_deeper_audiovisual_analysis_hash_reuse_rights_and_director_guidance(studio, tmp_path, monkeypatch):
    import json
    import subprocess
    from pathlib import Path

    from studio.agents.runtime import AgentRuntime
    from studio.agents.services.run_manager import ensure_production_run
    from studio.agents.specialists.director import run_director_intake
    from studio.media.inspect_reference_av import normalize as inspect_av_normalize
    from studio.projects import reference_snapshot
    from studio.reference_intelligence import reusable_reference_analysis
    from studio.reference_media import AudioFacts, VideoFacts
    from studio.storage import file_hash, store_file

    conf, client, _ = studio
    current = client.get("/api/v1/me").json()["data"]
    project = client.post(
        "/api/v1/projects",
        headers=HEADERS | {"Idempotency-Key": "create-av-proj"},
        json={"name": "AV Depth Project"},
    ).json()["data"]

    # 1. Generate real local MP4 with motion, cut transition, and audio bursts via FFmpeg
    src_mp4 = tmp_path / "sample.mp4"
    norm_mp4 = tmp_path / "norm.mp4"
    facts_mp4 = tmp_path / "facts_v.json"
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y",
            "-f", "lavfi", "-i", "color=c=navy:s=160x96:r=12:d=1.2[c1];"
            "color=c=gold:s=160x96:r=12:d=1.2,geq=r='min(255,200+50*sin(2*PI*T))':g='180':b='40'[c2];"
            "[c1][c2]concat=n=2:v=1:a=0",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=24000:d=2.4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src_mp4),
        ],
        check=True, capture_output=True, timeout=30,
    )
    inspect_av_normalize("video", src_mp4, norm_mp4, facts_mp4)
    vfacts = VideoFacts.model_validate(json.loads(facts_mp4.read_text("utf-8"))).model_dump(mode="json")
    assert vfacts["motion_observations"]["motion_cadence"] in {"minimal", "gentle", "moderate", "dynamic"}
    assert vfacts["motion_observations"]["primary_motion_zone"] in {"center", "edges", "uniform", "minimal"}
    assert vfacts["edit_observations"]["rhythm_profile"] in {"static", "deliberate", "balanced", "rapid"}
    assert vfacts["edit_observations"]["cuts_per_minute"] is not None
    assert vfacts["audio_observations"]["dynamic_range_db"] >= 0
    assert vfacts["audio_observations"]["cadence_profile"] in {"silent", "sparse_pauses", "conversational_bursts", "continuous_bed"}

    # 2. Generate real local audio WAV & measure dialogue/sound metrics
    src_wav = tmp_path / "sample.wav"
    norm_wav = tmp_path / "norm.wav"
    facts_wav = tmp_path / "facts_a.json"
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y",
            "-f", "lavfi", "-i", "sine=frequency=520:sample_rate=24000:d=1.5",
            "-c:a", "pcm_s16le", str(src_wav),
        ],
        check=True, capture_output=True, timeout=20,
    )
    inspect_av_normalize("audio", src_wav, norm_wav, facts_wav)
    afacts = AudioFacts.model_validate(json.loads(facts_wav.read_text("utf-8"))).model_dump(mode="json")
    assert afacts["audio_observations"]["active_fraction"] is not None
    assert afacts["audio_observations"]["zero_crossing_rate"] is not None

    # 3. Store video + audio assets with consent + rights and verify consented analysis
    vid_id = str(uuid4())
    aud_id = str(uuid4())
    vid_sha = file_hash(norm_mp4)
    aud_sha = file_hash(norm_wav)
    with db(conf, write=True) as session:
        store_file(conf, f"{current['workspace_id']}/{vid_id}", norm_mp4)
        store_file(conf, f"{current['workspace_id']}/{aud_id}", norm_wav)
        session.add(MediaAsset(
            id=vid_id, project_id=project["id"], user_id=current["id"], label="Cut Clip",
            source_type="upload", role="rhythm", rights="inspiration_only",
            source_sha256=vid_sha, sha256=vid_sha, size=norm_mp4.stat().st_size, mime="video/mp4",
            details=vfacts,
        ))
        session.add(MediaAsset(
            id=aud_id, project_id=project["id"], user_id=current["id"], label="Voice Cadence",
            source_type="upload", role="atmosphere", rights="authorized_reuse",
            source_sha256=aud_sha, sha256=aud_sha, size=norm_wav.stat().st_size, mime="audio/wav",
            details=afacts,
        ))

    sample_sheet = {"asset_id": vid_id, "image_url": "data:image/png;base64,fixture-sheet"}
    monkeypatch.setattr("studio.paid_intelligence.load_vision_images", lambda *_: [sample_sheet])

    prompts_seen: list[str] = []

    def av_eval(provider, credentials, model, prompt, schema, settings):
        prompts_seen.append(prompt)
        is_audio_only = "audio/wav" in prompt or ('"supports_visual_frames": false' in prompt)
        return {
            "spec": {
                "visual_language": "Clean flat geometry." if is_audio_only else "Warm gold reveal contrasting deep navy.",
                "editing": "Steady pace." if is_audio_only else "Single 1.2s midpoint cut.",
                "storytelling": "Continuous vocal pulse." if is_audio_only else "Two-act reveal from dark to bright.",
                "audio_observations": "Strong single tone with consistent headroom.",
                "motion_analysis": "Not supported for audio-only input." if is_audio_only else "Smooth uniform luminance ramp post-cut.",
                "editing_rhythm": "Steady acoustic cadence." if is_audio_only else "Deliberate two-beat rhythm.",
                "narrative_structure": "Tone bed establishment." if is_audio_only else "Hook setup followed by visual payoff.",
                "dialogue_sound_analysis": "Sustained mid-band tone without dead air.",
                "transferable_techniques": ["Open with low-luminance setup then reveal high-contrast motif."],
                "limitations": ["Fixture sampled probes only."],
            },
            "model": model,
            "usage": {"input_tokens": 180, "output_tokens": 90},
        }

    monkeypatch.setattr("studio.paid_intelligence.generate_spec", av_eval)
    for target_id in (vid_id, aud_id):
        q = _queue(client, {
            "operation_type": "reference_analysis",
            "project_id": project["id"],
            "reference_asset_id": target_id,
            "ceiling_micro_usd": 30_000,
            "authorize_spend": True,
            "authorize_reference_pixels": True,
        })
        assert q.status_code == 202, q.text
        assert process_paid_intelligence(conf)
        applied = client.post(f"{PATH}/{q.json()['data']['id']}/apply-reference", headers=HEADERS)
        assert applied.status_code == 200, applied.text
        sem = applied.json()["data"]["semantic"]
        assert sem["measured_observations"]
        assert sem["model_inferences"]["narrative_structure"]
        assert sem["limitations"]
        assert sem["consent_and_rights"]["consented"] is True
        assert sem["consent_and_rights"]["asset_sha256"] in {vid_sha, aud_sha}

    # Verify hash-keyed reuse: exact hash reuses accepted analysis; mutated hash excludes stale analysis!
    with db(conf, write=True) as session:
        asset_row = session.get(MediaAsset, vid_id)
        assert reusable_reference_analysis(asset_row) is not None
        assert reusable_reference_analysis(asset_row, expected_sha256="f" * 64) is None
        asset_row.sha256 = "f" * 64
        assert reference_snapshot(asset_row).get("interpretation") is None
        asset_row.sha256 = vid_sha  # restore valid hash for job creation

    # Enqueue video job and verify Director receives accepted audiovisual guidance + rights BEFORE Director LLM call
    job_res = client.post(
        "/api/v1/videos",
        headers=HEADERS | {"Idempotency-Key": "av-dir-job"},
        json={
            "topic": "Rhythm & contrast study",
            "project_id": project["id"],
            "reference_asset_ids": [vid_id, aud_id],
        },
    )
    assert job_res.status_code == 202, job_res.text
    job_id = job_res.json()["data"]["job_id"]

    director_prompts: list[str] = []

    def capture_director(provider, credentials, model, prompt, schema, settings):
        director_prompts.append(prompt)
        return {
            "spec": {
                "title": "Rhythm Study",
                "audience": "Creators",
                "purpose": "Teach visual pacing",
                "main_message": "Contrast and cut timing shape viewer attention.",
                "tone": "Focused",
                "visual_language": "Dark navy to warm gold reveal",
                "narrative_approach": "Setup then contrast payoff",
                "animation_style": "motion_graphics",
                "color_palette": ["#102030", "#f4c430"],
                "typography_direction": "Clean sans bold",
                "creative_constraints": ["Honor inspiration_only rights without copying source frames"],
                "audio_identity": "Controlled midrange bed",
                "restrictions": ["Original generated motion only"],
            },
            "model": model,
            "usage": {"input_tokens": 120, "output_tokens": 80},
        }

    monkeypatch.setattr("studio.agents.runtime.generate_spec", capture_director)
    with db(conf) as session:
        job_row = session.get(Job, job_id)
    run = ensure_production_run(conf, job=job_row)
    rt = AgentRuntime(conf, workspace_id=job_row.workspace_id, project_id=project["id"], job_id=job_id, production_run_id=run.id)
    _, _, _ = run_director_intake(
        conf,
        runtime=rt,
        job=job_row,
        model_policy=job_row.applied["agent_model_policy"],
        feature_flags=job_row.applied.get("execution") or {},
    )
    assert len(director_prompts) == 1
    assert "reference_direction_guidance" in director_prompts[0]
    assert "transferable_techniques_only" in director_prompts[0]
    assert "motion_observations" in director_prompts[0]
    with db(conf) as session:
        updated = session.get(Job, job_id)
        saved_guidance = updated.applied.get("reference_direction_guidance")
        assert saved_guidance["accepted_count"] == 2
        assert Path(facts_mp4).is_file()
