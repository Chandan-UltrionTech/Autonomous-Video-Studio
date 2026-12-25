"""P4 tests: independent vertical cuts extracted from P3 L1 390s fixture with lineage & cycle guards."""

from __future__ import annotations

import json

import pytest
from studio.config import Config
from studio.contracts import Error
from studio.cuts import (
    create_cut_source,
    flag_descendants_for_review,
)
from studio.db import User, Workspace, bootstrap, create_schema, db
from studio.media.program_assembly import sha256_file


def test_two_independent_l1_vertical_cuts_lineage_and_cycle_rejection(tmp_path, monkeypatch, campaign_cuts):
    monkeypatch.setenv("STUDIO_NO_SPEND", "1")
    parent_mp4, cut1, cut2, out_dir = campaign_cuts
    parent_sha = sha256_file(parent_mp4)
    assert cut1["width"] == 360 and cut1["height"] == 640
    assert cut2["width"] == 360 and cut2["height"] == 640
    assert abs(cut1["duration_seconds"] - 45.0) <= 0.1
    assert abs(cut2["duration_seconds"] - 45.0) <= 0.1
    assert cut1["decoded_frames"] == cut2["decoded_frames"] == 1350
    assert cut1["output_sha256"] != cut2["output_sha256"]

    (out_dir / "cuts-manifest.json").write_text(
        json.dumps({"parent_sha256": parent_sha, "cut1": cut1, "cut2": cut2}, indent=2),
        encoding="utf-8",
    )

    conf = Config(data_dir=tmp_path, permit_http=True, database_url="")
    create_schema(conf)
    bootstrap(conf, "Ultrion Cuts", "editor@ultrion.test", "correct-horse-battery-staple!")

    with db(conf, write=True) as session:
        ws = session.query(Workspace).first()
        user = session.query(User).first()
        c1 = create_cut_source(
            session,
            workspace_id=ws.id,
            child_version_id="ver-cut-1",
            parent_version_id="ver-l1-master",
            parent_sha256=parent_sha,
            source_ranges=[{"start_ms": 90_000, "end_ms": 135_000}],
            crop_spec={"mode": "reflow_table", "target_aspect": "9:16"},
            cta_text="Save this for your next AI meeting.",
            created_by=user.id,
        )
        c2 = create_cut_source(
            session,
            workspace_id=ws.id,
            child_version_id="ver-cut-2",
            parent_version_id="ver-l1-master",
            parent_sha256=parent_sha,
            source_ranges=[{"start_ms": 210_000, "end_ms": 255_000}],
            crop_spec={"mode": "center_crop", "target_aspect": "9:16"},
            cta_text="Message us PROCESS.",
            created_by=user.id,
        )
        assert c1.child_version_id != c2.child_version_id

        # Out-of-window duration rejected (e.g. 20s < 30s)
        with pytest.raises(Error) as exc:
            create_cut_source(
                session,
                workspace_id=ws.id,
                child_version_id="ver-cut-short",
                parent_version_id="ver-l1-master",
                parent_sha256=parent_sha,
                source_ranges=[{"start_ms": 90_000, "end_ms": 110_000}],
            )
        assert exc.value.code == "CUT_DURATION_INVALID"

        # Cycle detection: self-cycle and 2-node cycle rejected
        with pytest.raises(Error) as exc:
            create_cut_source(
                session,
                workspace_id=ws.id,
                child_version_id="ver-cut-1",
                parent_version_id="ver-cut-1",
                parent_sha256=parent_sha,
                source_ranges=[{"start_ms": 0, "end_ms": 30_000}],
            )
        assert exc.value.code == "CUT_LINEAGE_CYCLE"
        with pytest.raises(Error) as exc:
            create_cut_source(
                session,
                workspace_id=ws.id,
                child_version_id="ver-l1-master",
                parent_version_id="ver-cut-1",
                parent_sha256=parent_sha,
                source_ranges=[{"start_ms": 0, "end_ms": 30_000}],
            )
        assert exc.value.code == "CUT_LINEAGE_CYCLE"

        # Parent revision flags unpublished descendants for fresh review, keeps published history intact
        c2.status = "published"
        flagged = flag_descendants_for_review(session, ws.id, "ver-l1-master")
        assert flagged == ["ver-cut-1"]
        assert c1.needs_fresh_review is True
        assert c2.needs_fresh_review is False


def test_child_caption_window():
    from studio.cuts import cut_cues

    scenes = [{"start_seconds": 87, "end_seconds": 97, "caption_text": "First"},
              {"start_seconds": 134, "end_seconds": 138, "caption_text": "Last"}]
    assert cut_cues(scenes, 90000, 135000, [{"start_ms": 0, "end_ms": 3000, "text": "Edit"}]) == [
        (0, 3000, "Edit"), (3000, 7000, "First"), (44000, 45000, "Last")]


def test_persist_l1_children(tmp_path, campaign_master):
    from studio.cuts import render_cut
    from studio.db import Artifact, DeliveryVariant, Job, Version, uid
    from studio.storage import store_file

    conf = Config(data_dir=tmp_path, permit_http=True, database_url="")
    create_schema(conf)
    bootstrap(conf, "Cuts", "editor@ultrion.test", "correct-horse-battery-staple!")
    with db(conf, write=True) as session:
        ws, user = session.query(Workspace).first(), session.query(User).first()
        key = f"{ws.id}/{uid()}"
        sha, size = store_file(conf, key, campaign_master[0])
        job = Job(id=uid(), workspace_id=ws.id, user_id=user.id, active_version_id=uid(), status="awaiting_review",
                  config={}, applied={}, idempotency_key=uid(), request_hash=sha)
        session.add(job)
        session.flush()
        parent = Version(id=job.active_version_id, job_id=job.id, number=1, sha256=sha, spec={}, research={},
                         qa={}, metadata_={}, provenance={})
        session.add(parent)
        session.flush()
        session.add(Artifact(version_id=parent.id, kind="video", storage_key=key, sha256=sha, size=size,
                             mime="video/mp4", filename="video.mp4"))
        hashes = set()
        for start in [90000, 210000]:
            row = create_cut_source(session, workspace_id=ws.id, child_version_id=uid(), parent_version_id=parent.id,
                                    parent_sha256=sha, source_ranges=[{"start_ms": start, "end_ms": start+45000}],
                                    crop_spec={"mode": "reflow_table"}, cta_text="Review the example.",
                                    caption_decisions={"mode": "burn_in", "cues": [
                                        {"start_ms": 0, "end_ms": 3000, "text": "Opening"}]})
            child = render_cut(conf, session, row, parent, job, user.id)
            assert render_cut(conf, session, row, parent, job, user.id).id == child.id
            assert child.status == "awaiting_review" and child.id != job.id
            hashes.add(session.get(Version, child.active_version_id).sha256)
            assert session.query(Artifact).filter_by(version_id=child.active_version_id).count() == 2
            assert session.query(DeliveryVariant).filter_by(job_id=child.id).count() == 1
        assert len(hashes) == 2


def test_cut_lineage_clips_evidence_and_rebases_vtt():
    from studio.cuts import cut_evidence, parse_cut_vtt

    pair = {"span_id": "invoice", "source_in_ms": 5000, "source_out_ms": 11000,
            "final_in_ms": 88000, "final_out_ms": 94000, "events": ["invoice_input"]}
    assert cut_evidence([pair], 90000, 135000) == [
        pair | {"source_in_ms": 7000, "final_in_ms": 0, "final_out_ms": 4000, "partial": True}]
    assert cut_evidence([pair], 210000, 255000) == []
    assert parse_cut_vtt("WEBVTT\n\n00:01:28.000 --> 00:01:34.000\nA &amp; B\n") == [
        (88000, 94000, "A & B")]


def test_black_logo_guard():
    import base64
    import io

    from PIL import Image
    from studio.portrait import logo_card

    def fixture(color):
        image = Image.new("RGBA", (6, 6))
        image.putpixel((2, 2), color)
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode()

    plate = logo_card(fixture((0, 0, 0, 255)))
    assert plate.getpixel((0, 0)) == (255, 255, 255, 255)
    assert plate.getpixel((8, 19)) == (0, 0, 0, 255)
    for bad in [fixture((255, 255, 255, 255)), "not PNG", "x"*131073]:
        with pytest.raises(Error, match="black transparent"):
            logo_card(bad)
