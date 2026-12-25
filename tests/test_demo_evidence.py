"""P4 tests: authentic demo evidence clearance, S25 event binding, and negative controls."""

from __future__ import annotations

import hashlib

import pytest
from studio.campaigns import apply_import, create_campaign, load_seed, preview_import
from studio.config import Config
from studio.contracts import Error
from studio.db import CampaignIdea, User, Workspace, bootstrap, create_schema, db
from studio.demo_evidence import (
    REQUIRED_S25_EVENTS,
    record_evidence_span,
    verify_evidence_for_idea,
)


def _setup(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_NO_SPEND", "1")
    conf = Config(data_dir=tmp_path, permit_http=True, database_url="")
    create_schema(conf)
    bootstrap(conf, "Ultrion Demo", "owner@ultrion.test", "correct-horse-battery-staple!")
    with db(conf, write=True) as session:
        ws = session.query(Workspace).first()
        user = session.query(User).first()
        camp = create_campaign(
            session,
            ws.id,
            campaign_key="ultrion-tech-v1",
            name="Ultrion Tech",
            audience="India SME owners",
            brand_name="Ultrion Tech",
        )
        seed = load_seed()
        prev = preview_import(session, ws.id, camp, seed)
        apply_import(session, ws.id, camp, user.id, seed, prev["preview_digest"])
        s25 = session.query(CampaignIdea).filter_by(workspace_id=ws.id, bank_id="S25").first()
        return conf, ws.id, user.id, s25.id


def test_evidence_clearance_s25_events_and_negative_controls(tmp_path, monkeypatch):
    conf, ws_id, user_id, s25_id = _setup(tmp_path, monkeypatch)
    sha = hashlib.sha256(b"fictional-invoice-capture").hexdigest()

    with db(conf, write=True) as session:
        # Missing evidence blocks S25
        with pytest.raises(Error) as exc:
            verify_evidence_for_idea(session, workspace_id=ws_id, idea_id=s25_id, required_events=REQUIRED_S25_EVENTS)
        assert exc.value.code == "EVIDENCE_MISSING"

        # Client exception without written permission reference is denied
        with pytest.raises(Error) as exc:
            record_evidence_span(
                session,
                workspace_id=ws_id,
                idea_id=s25_id,
                source_sha256=sha,
                source_duration_ms=60_000,
                in_ms=0,
                out_ms=10_000,
                feature_name="invoice_ocr",
                claim="Reads vendor and date",
                dataset_kind="client_exception",
                permission_ref=None,
            )
        assert exc.value.code == "EVIDENCE_PERMISSION_REQUIRED"

        # Out-of-bounds range rejected
        with pytest.raises(Error) as exc:
            record_evidence_span(
                session,
                workspace_id=ws_id,
                idea_id=s25_id,
                source_sha256=sha,
                source_duration_ms=60_000,
                in_ms=50_000,
                out_ms=65_000,
                feature_name="invoice_ocr",
                claim="Too long",
            )
        assert exc.value.code == "EVIDENCE_RANGE_INVALID"

        # Cleared span missing uncertain_field/human_check fails S25 verification
        sp1 = record_evidence_span(
            session,
            workspace_id=ws_id,
            idea_id=s25_id,
            source_sha256=sha,
            source_duration_ms=60_000,
            in_ms=0,
            out_ms=20_000,
            feature_name="invoice_ocr",
            claim="Shows crooked invoice and extracted vendor/date/total",
            event_tags=["invoice_input", "extracted_fields"],
            dataset_kind="fictional",
            clearance_status="cleared",
            cleared_by=user_id,
        )
        with pytest.raises(Error) as exc:
            verify_evidence_for_idea(session, workspace_id=ws_id, idea_id=s25_id, required_events=REQUIRED_S25_EVENTS)
        assert exc.value.code == "EVIDENCE_EVENT_MISSING"
        assert "uncertain_field" in str(exc.value)

        # Adding expired span does not clear it
        record_evidence_span(
            session,
            workspace_id=ws_id,
            idea_id=s25_id,
            source_sha256=sha,
            source_duration_ms=60_000,
            in_ms=20_000,
            out_ms=45_000,
            feature_name="invoice_ocr",
            claim="Expired demo clip",
            event_tags=["uncertain_field", "human_check"],
            clearance_status="cleared",
            cleared_by=user_id,
            expires_at="2020-01-01T00:00:00+00:00",
        )
        with pytest.raises(Error) as exc:
            verify_evidence_for_idea(session, workspace_id=ws_id, idea_id=s25_id, required_events=REQUIRED_S25_EVENTS)
        assert exc.value.code == "EVIDENCE_EVENT_MISSING"

        # Valid cleared span covering remaining events passes S25 verification
        sp2 = record_evidence_span(
            session,
            workspace_id=ws_id,
            idea_id=s25_id,
            source_sha256=sha,
            source_duration_ms=60_000,
            in_ms=20_000,
            out_ms=45_000,
            feature_name="invoice_ocr",
            claim="Flags uncertain tax line and routes to human reviewer",
            event_tags=["uncertain_field", "human_check"],
            clearance_status="cleared",
            cleared_by=user_id,
            transforms={"crop": "center_zoom_1.2x"},
        )
        result = verify_evidence_for_idea(session, workspace_id=ws_id, idea_id=s25_id, required_events=REQUIRED_S25_EVENTS)
        assert result["cleared"] is True
        assert set(result["span_ids"]) == {sp1.id, sp2.id}
        assert len(result["comparison_pairs"]) == 2

        # Cross-tenant lookup reveals nothing
        with pytest.raises(Error) as exc:
            verify_evidence_for_idea(session, workspace_id="other-ws", idea_id=s25_id)
        assert exc.value.code == "EVIDENCE_MISSING"

def test_recording_insert_replaces_only_selected_frames(tmp_path):
    import subprocess

    from studio.media.program_assembly import generate_fixture_chapter_mp4, insert_recording, sha256_file

    base, source, result = [tmp_path / f"{name}.mp4" for name in ("base", "source", "result")]
    for path, color in [(base, "blue"), (source, "red")]:
        generate_fixture_chapter_mp4(path, width=160, height=90, fps=30, duration_seconds=3, color=color)
    args = dict(in_ms=500, out_ms=1500, final_ms=1000)
    with pytest.raises(ValueError):
        insert_recording(base, source, result, sha256="0"*64, **args)
    report = insert_recording(base, source, result, sha256=sha256_file(source), **args)
    assert report["final_out_ms"] == 2000
    for second in ("0.5", "1.5", "2.5"):
        pixel = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", second, "-i", str(result),
                                         "-frames:v", "1", "-vf", "scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
        assert (pixel[0] > pixel[2]) == (second == "1.5")


def test_mapping_requires_upload_and_current_clearance(tmp_path, monkeypatch):
    from studio.campaigns import pin_job_to_idea_revision
    from studio.db import Job, MediaAsset, Project, uid
    from studio.demo_evidence import cleared_recordings, require_comparison, resolve_recordings
    from studio.media.program_assembly import composite_recordings, generate_fixture_chapter_mp4
    from studio.storage import store_file

    conf, ws, reviewer, idea_id = _setup(tmp_path, monkeypatch)
    source = tmp_path/"capture.mp4"
    generate_fixture_chapter_mp4(source, width=160, height=90, fps=30, duration_seconds=3)
    aid = uid()
    sha, size = store_file(conf, f"{ws}/{aid}", source)
    with db(conf, write=True) as session:
        project = Project(id=uid(), workspace_id=ws, user_id=reviewer, name="Evidence")
        session.add(project)
        session.flush()
        asset = MediaAsset(id=aid, project_id=project.id, user_id=reviewer, label="Test", source_type="generated",
                           role="source", rights="authorized_reuse", source_sha256=sha, sha256=sha, size=size,
                           mime="video/mp4", details={"duration_seconds": 3})
        session.add(asset)
        idea = session.get(CampaignIdea, idea_id)
        idea.evidence_status = "cleared"
        span = record_evidence_span(session, workspace_id=ws, idea_id=idea_id, source_sha256=sha,
                                    source_artifact_id=aid, source_duration_ms=3000, in_ms=0, out_ms=2000,
                                    event_tags=list(REQUIRED_S25_EVENTS), clearance_status="cleared",
                                    cleared_by=reviewer, feature_name="Invoice", claim="Fixture")
        with pytest.raises(Error):
            resolve_recordings(session, conf, ws, idea)
        asset.source_type = "upload"
        assert resolve_recordings(session, conf, ws, idea)[0][0].id == span.id
        with pytest.raises(Error):
            resolve_recordings(session, conf, uid(), idea)
        job = Job(id=uid(), workspace_id=ws, user_id=reviewer, status="generating", request_hash=sha,
                  idempotency_key=uid(), applied={}, config={
                      "execution": {"workflow_engine": "langgraph_v1", "graph_version": "3.0.0"},
                      "production_profile": {"kind": "short", "editorial_revision": idea.current_revision_id,
                                             "cleared_asset_hashes": [sha]}})
        session.add(job)
        session.flush()
        pin_job_to_idea_revision(session, ws, job.id, idea.current_revision_id, conf=conf)
        records = cleared_recordings(session, conf, ws, job.id)
        with pytest.raises(Error):
            require_comparison(session, conf, job, [])
        base = tmp_path/"generated.mp4"
        generate_fixture_chapter_mp4(base, width=160, height=90, fps=30, duration_seconds=3, color="red")
        final, pairs = composite_recordings(base, records)
        assert final.is_file() and final != base
        require_comparison(session, conf, job, pairs)
        span.expires_at = "2020-01-01T00:00:00+00:00"
        with pytest.raises(Error):
            resolve_recordings(session, conf, ws, idea)
        span.expires_at, span.superseded_by_id = None, uid()
        with pytest.raises(Error):
            resolve_recordings(session, conf, ws, idea)
        span.superseded_by_id, span.clearance_status = None, "pending"
        with pytest.raises(Error):
            resolve_recordings(session, conf, ws, idea)
