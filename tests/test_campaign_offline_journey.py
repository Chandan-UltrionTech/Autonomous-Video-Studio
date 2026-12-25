"""P8 integrated offline journey against the real FastAPI app, SQLite DB, and retained fixture media."""

from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi.testclient import TestClient
from studio.api import create_app
from studio.campaign_outcomes import record_creative_release
from studio.config import Config
from studio.db import Account, Job, User, Workspace, bootstrap, create_schema, db
from studio.distribution import DistributionLedger
from studio.media.program_assembly import sha256_file
from studio.release_reservations import release_payload_hash, verify_campaign_release_guard


def test_full_offline_ultrion_journey(tmp_path, monkeypatch, campaign_cuts):
    monkeypatch.setenv("STUDIO_NO_SPEND", "1")
    monkeypatch.delenv("STUDIO_ENABLE_LONG_PROGRAMS", raising=False)
    conf = Config(data_dir=tmp_path, permit_http=True, database_url="")
    create_schema(conf)
    slug = bootstrap(conf, "Ultrion E2E", "admin@ultrion.test", "correct-horse-battery-staple!")
    headers = {"X-Studio-Request": "1"}

    # Seed Yug (separate reviewer ID) and an allowlisted YouTube account
    with db(conf, write=True) as session:
        ws = session.query(Workspace).first()
        yug = User(
            workspace_id=ws.id,
            email="yug@ultrion.test",
            password_hash="not-used-in-offline-test",
            roles=["reviewer"],
        )
        yt = Account(
            workspace_id=ws.id,
            platform="youtube",
            remote_account_id="UC_ULTRION_OFFLINE",
            name="Ultrion Tech YT",
            status="ready",
            encrypted="offline-dummy",
            daily_publish_cap=1,
        )
        session.add_all([yug, yt])
        session.flush()
        ws_id, yug_id, yt_id = ws.id, yug.id, yt.id

    app = create_app(conf)
    with TestClient(app) as client:
        assert client.post(
            "/api/v1/auth/login",
            json={"workspace": slug, "email": "admin@ultrion.test", "password": "correct-horse-battery-staple!"},
            headers=headers,
        ).status_code == 200

        # 1. Server capability confirms long execution gated while drafting allowed
        caps = client.get("/api/v1/production-profiles").json()["data"]
        long_cap = next(p for p in caps["profiles"] if p["kind"] == "long")
        assert long_cap["duration_min_seconds"] == 300
        assert long_cap["duration_max_seconds"] == 420
        assert long_cap["execution_available"] is False
        assert long_cap["draft_preparation_allowed"] is True

        # 2. Create campaign & import 48-row reviewed seed (preview -> apply)
        camp = client.post(
            "/api/v1/campaigns",
            json={
                "campaign_key": "ultrion-tech-v1",
                "name": "Ultrion Tech",
                "audience": "India SME owners, ops and finance heads",
                "brand_name": "Ultrion Tech",
                "logo_requirement": "Keep the logo black, as on the website.",
            },
            headers=headers | {"Idempotency-Key": "e2e-camp"},
        ).json()["data"]
        camp_id = camp["id"]
        from tests.campaign_fixture import contrast_probe

        policy_url = f"/api/v1/campaigns/{camp_id}/policy"
        assert client.patch(policy_url, json={"logo_png": "bad"}, headers=headers).status_code == 422
        brand = client.patch(policy_url, json={"logo_png": contrast_probe()}, headers=headers)
        assert brand.status_code == 200, brand.text
        logo = brand.json()["data"]["settings"]["approved_logo"]
        assert len(logo["sha256"]) == 64

        prev = client.post(f"/api/v1/campaigns/{camp_id}/ideas/import", json={"mode": "preview"}, headers=headers).json()["data"]
        assert len(prev["added"]) == 48
        applied = client.post(
            f"/api/v1/campaigns/{camp_id}/ideas/import",
            json={"mode": "apply", "preview_digest": prev["preview_digest"]},
            headers=headers | {"Idempotency-Key": "e2e-import"},
        ).json()["data"]
        assert len(applied["created_or_updated"]) == 48

        ideas = {i["bank_id"]: i for i in client.get(f"/api/v1/campaigns/{camp_id}/ideas").json()["data"]}

        # 3. Verify key script/exception/gate rows via live API
        s1 = client.post(f"/api/v1/ideas/{ideas['S1']['id']}/prepare", headers=headers).json()["data"]
        s2 = client.post(f"/api/v1/ideas/{ideas['S2']['id']}/prepare", headers=headers).json()["data"]
        s3 = client.post(f"/api/v1/ideas/{ideas['S3']['id']}/prepare", headers=headers).json()["data"]
        s15 = client.post(f"/api/v1/ideas/{ideas['S15']['id']}/prepare", headers=headers).json()["data"]
        s25 = client.post(f"/api/v1/ideas/{ideas['S25']['id']}/prepare", headers=headers).json()["data"]
        s33 = client.post(f"/api/v1/ideas/{ideas['S33']['id']}/prepare", headers=headers).json()["data"]
        l1 = client.post(f"/api/v1/ideas/{ideas['L1']['id']}/prepare", headers=headers).json()["data"]

        assert s1["source_mode"] == "script"
        assert s3["source_mode"] == "brief_only" and s3["supplied_voiceover"] is None
        assert "comments" in s2["cta"]["text"].lower()
        assert "save" in s15["cta"]["text"].lower()
        assert "TEAM" in s33["cta"]["text"]
        assert s25["status"] == "blocked_awaiting_footage"
        evidence_url = f"/api/v1/ideas/{ideas['S25']['id']}"
        assert client.patch(evidence_url + "/evidence-status", json={"status": "cleared"},
                            headers=headers).status_code == 409
        assert client.patch(evidence_url + "/evidence-status", json={"status": "not_required"},
                            headers=headers).status_code == 409
        fake = {"source_sha256": "a"*64, "source_duration_ms": 10000, "in_ms": 0, "out_ms": 10000,
                "claim": "invoice", "feature_name": "upload", "clearance_status": "cleared"}
        assert client.post(evidence_url + "/evidence-spans", json=fake,
                           headers=headers | {"Idempotency-Key": "bad-span"}).status_code == 422
        assert l1["duration_seconds"] == 390 and l1["aspect_ratio"] == "16:9"

        # 4. Five-item private draft batch preparation (creates zero jobs)
        batch = client.post(
            f"/api/v1/campaigns/{camp_id}/ideas/prepare-batch",
            json={"idea_ids": [ideas[k]["id"] for k in ("S1", "S2", "S15", "S25", "S33")]},
            headers=headers,
        ).json()["data"]
        assert batch["count"] == 5 and batch["draft_only"] is True

        # 5. Verify P3 390s L1 fixture + two P4 9:16 cuts exist and are pinned
        l1_mp4, first, second, _ = campaign_cuts
        c1_mp4, c2_mp4 = Path(first["output_path"]), Path(second["output_path"])
        assert l1_mp4.is_file() and c1_mp4.is_file() and c2_mp4.is_file()
        l1_sha = sha256_file(l1_mp4)
        from studio.db import Version

        with db(conf, write=True) as session:
            master = Job(workspace_id=ws_id, user_id=yug_id, status="review",
                         idempotency_key="master", request_hash=l1_sha, config={}, applied={},
                         priority=1, reserved=0, active_version_id="ver-l1-master")
            session.add(master)
            session.flush()
            from studio.campaigns import pin_job_to_idea_revision

            master_id = master.id
            pin_job_to_idea_revision(session, ws_id, master_id, l1["idea_revision_id"])
            assert master.applied["campaign_logo"] == logo
            session.add(Version(id="ver-l1-master", job_id=master.id, number=1, sha256=l1_sha,
                                spec={}, research={}, metadata_={}, provenance={},
                                qa={"ffprobe": {"format": {"duration": "390"}}}))
        invalid = {"child_version_id": "invalid-cut", "parent_sha256": l1_sha,
                   "source_ranges": [{"start_ms": 370000, "end_ms": 410000}]}
        for key, body in [("range", invalid), ("hash", invalid | {"parent_sha256": "0"*64})]:
            result = client.post("/api/v1/versions/ver-l1-master/cuts", json=body,
                                 headers=headers | {"Idempotency-Key": "bad-cut-" + key})
            assert result.status_code == (422 if key == "range" else 409), result.text

        cut1_res = client.post(
            "/api/v1/versions/ver-l1-master/cuts",
            json={
                "child_version_id": "ver-l1-cut-1",
                "parent_sha256": l1_sha,
                "source_ranges": [{"start_ms": 90_000, "end_ms": 135_000}],
                "cta_text": "Save this for your next AI meeting.",
            },
            headers=headers | {"Idempotency-Key": "e2e-cut-1"},
        )
        assert cut1_res.status_code == 201
        assert cut1_res.json()["data"]["crop_spec"]["logo_png"] == logo["png"]
        cut2_res = client.post(
            "/api/v1/versions/ver-l1-master/cuts",
            json={
                "child_version_id": "ver-l1-cut-2",
                "parent_sha256": l1_sha,
                "source_ranges": [{"start_ms": 210_000, "end_ms": 255_000}],
                "cta_text": "Message us PROCESS.",
            },
            headers=headers | {"Idempotency-Key": "e2e-cut-2"},
        )
        assert cut2_res.status_code == 201

        # Synthetic test pattern checks byte identity and rights only. It is never demo evidence.
        from studio.db import MediaAsset, Project, uid
        from studio.storage import artifact_path, store_file

        asset_id = uid()
        with db(conf, write=True) as session:
            project = Project(workspace_id=ws_id, user_id=yug_id, name="Isolated fixture")
            session.add(project)
            session.flush()
            session.add(MediaAsset(id=asset_id, project_id=project.id, user_id=yug_id, label="Test pattern",
                                   source_type="upload", role="reference", rights="authorized_reuse",
                                   source_sha256=l1_sha, sha256=l1_sha, size=l1_mp4.stat().st_size,
                                   mime="video/mp4", details={"duration_seconds": 390}))
            store_file(conf, f"{ws_id}/{asset_id}", l1_mp4, expected_sha256=l1_sha)
        assert client.get(evidence_url + "/recordings").json()["data"][0]["duration_ms"] == 390000
        span_body = fake | {"source_artifact_id": asset_id, "source_sha256": l1_sha,
                            "source_duration_ms": 390000, "claim": "Media integrity fixture only"}
        saved = client.post(evidence_url + "/evidence-spans", json=span_body,
                            headers=headers | {"Idempotency-Key": "fixture-span"})
        assert saved.status_code == 201, saved.text
        check = client.post(evidence_url + "/verify-evidence", json=[], headers=headers)
        assert check.status_code == 409 and "EVIDENCE_EVENT_MISSING" in check.text
        # Non-S25 checks must still validate the source at verification time.
        other_url = f"/api/v1/ideas/{ideas['S26']['id']}"
        assert client.post(other_url + "/evidence-spans", json=span_body,
                           headers=headers | {"Idempotency-Key": "other-span"}).status_code == 201
        assert client.post(other_url + "/verify-evidence", json=[], headers=headers).status_code == 200
        with db(conf, write=True) as session:
            session.get(MediaAsset, asset_id).rights = "revoked"
        assert client.post(other_url + "/verify-evidence", json=[], headers=headers).status_code == 409
        with db(conf, write=True) as session:
            session.get(MediaAsset, asset_id).rights = "authorized_reuse"
        path = artifact_path(conf, f"{ws_id}/{asset_id}")
        path.unlink()
        path.write_bytes(b"changed")
        assert client.patch(other_url + "/evidence-status", json={"status": "cleared"}, headers=headers).status_code == 409
        assert client.post(other_url + "/verify-evidence", json=[], headers=headers).status_code == 409

        # 6. Configure Yug's approver policy & reserve midnight IST slot
        pol = client.patch(
            f"/api/v1/campaigns/{camp_id}/policy",
            json={"approver_user_id": yug_id, "allowed_account_ids": [yt_id]},
            headers=headers,
        )
        assert pol.status_code == 200
        with db(conf, write=True) as session:
            producer = User(workspace_id=ws_id, email="producer@example.test", password_hash="fixture", roles=["producer"])
            session.add(producer)
            session.flush()
            producer_id = producer.id
        assert client.patch(f"/api/v1/campaigns/{camp_id}/policy", json={"approver_user_id": producer_id},
                            headers=headers).status_code == 403
        policy_rev = pol.json()["data"]["policy_revision"]

        from studio.db import DeliverySet, DeliveryVariant, ProductionTarget
        from studio.platform_profiles import resolve_profile

        with db(conf, write=True) as session:
            profile = resolve_profile(session, platform="youtube", surface="standard")
            target = ProductionTarget(workspace_id=ws_id, job_id=master_id, platform_profile_id=profile.id,
                                      profile_snapshot_hash=profile.profile_hash, publish_account_id=yt_id)
            group = DeliverySet(workspace_id=ws_id, job_id=master_id, source_version_id="ver-l1-master",
                                set_number=1, manifest_sha256=l1_sha)
            session.add_all([target, group])
            session.flush()
            session.add(DeliveryVariant(
                id="var-l1-yt", job_id=master_id, workspace_id=ws_id, account_id=yt_id,
                delivery_set_id=group.id, target_id=target.id, source_version_id="ver-l1-master",
                media_sha256=l1_sha, platform="youtube", surface="standard",
                width=640, height=360, fps=30, codec="h264", duration_ms=390000,
                storage_key="fixture", metadata_sha256=l1_sha, profile_snapshot_hash=profile.profile_hash,
                adaptation_strategy="copy", render_fingerprint=l1_sha, file_size=l1_mp4.stat().st_size,
                cover_sha256=hashlib.sha256(b"l1-thumb").hexdigest(), status="ready_for_approval",
            ))
            from PIL import Image

            cover_id = uid()
            cover_file = artifact_path(conf, f"{ws_id}/{cover_id}")
            Image.new("RGB", (1280, 720), "blue").save(cover_file, "PNG")
            cover_hash = sha256_file(cover_file)
            session.add(MediaAsset(id=cover_id, project_id=project.id, user_id=yug_id, label="Master cover",
                                   source_type="upload", role="reference", rights="authorized_reuse",
                                   source_sha256=cover_hash, sha256=cover_hash, size=cover_file.stat().st_size,
                                   mime="image/png", details={}))
        url = "/api/v1/deliveries/var-l1-yt/cover"
        assert client.get(url+"-options").json()["data"][0]["id"] == cover_id
        cover_body = {"asset_id":cover_id, "asset_sha256":cover_hash,
                      "previous_sha256":hashlib.sha256(b"l1-thumb").hexdigest()}
        assert client.patch(url, json=cover_body | {"asset_id":uid()}, headers=headers).status_code == 409
        selection = client.patch(url, json=cover_body, headers=headers)
        assert selection.status_code == 200, selection.text
        assert selection.json()["data"]["cover_sha256"] == cover_hash
        assert client.get(url).headers["content-type"] == "image/png"
        assert client.patch(url, json=cover_body, headers=headers).status_code == 409
        assert client.post("/api/v1/deliveries/unknown/reserve",
                           json={"campaign_id":camp_id, "account_id":yt_id,
                                 "scheduled_at":"2026-12-23T00:15:00+05:30"},
                           headers=headers | {"Idempotency-Key":"unknown-release"}).status_code == 404
        res = client.post(
            "/api/v1/deliveries/var-l1-yt/reserve",
            json={
                "campaign_id": camp_id,
                "account_id": yt_id,
                "scheduled_at": "2026-12-23T00:15:00+05:30",
                "display_timezone": "Asia/Kolkata",
                "daily_cap": 1,
            },
            headers=headers | {"Idempotency-Key": "e2e-res-1"},
        )
        assert res.status_code == 201
        rdata = res.json()["data"]
        assert rdata["scheduled_at_utc"] == "2026-12-22T18:45:00+00:00"
        assert rdata["local_date"] == "2026-12-23"

        # 7. Verify guard + offline distribution ledger + enquiry/weekly outcomes
        with db(conf, write=True) as session:
            from studio.db import Campaign, ReleaseReservation
            camp_row = session.get(Campaign, camp_id)
            acc_row = session.get(Account, yt_id)
            res_row = session.get(ReleaseReservation, rdata["id"])
            h = release_payload_hash(
                variant_id="var-l1-yt",
                media_sha256=l1_sha,
                metadata={"title": "L1"},
                thumbnail_sha256=cover_hash,
                account_id=yt_id,
                remote_account_id="UC_ULTRION_OFFLINE",
                surface="standard",
                visibility="private",
                scheduled_at_utc=res_row.scheduled_at_utc,
                policy_revision=policy_rev,
                reservation_id=res_row.id,
            )
            res_row.approval_hash = h
            session.flush()
            verify_campaign_release_guard(
                session,
                workspace_id=ws_id,
                campaign=camp_row,
                actor_id=yug_id,
                actor_roles=["reviewer"],
                account=acc_row,
                reservation=res_row,
                payload_hash=h,
            )

            import pytest
            from studio.contracts import Error
            from studio.release_reservations import guard_variant, reject_campaign_legacy_release

            variant = session.get(DeliveryVariant, "var-l1-yt")
            metadata = {"title": "L1", "scheduled_at": res_row.scheduled_at_utc, "campaign_cover_asset":cover_id}
            with pytest.raises(Error):
                reject_campaign_legacy_release(session, session.get(Job, master_id))
            from studio.delivery import approve_delivery_variant

            job = session.get(Job, master_id)
            job.active_version_id = "new-master"
            with pytest.raises(Error) as stale:
                guard_variant(session, variant, yt_id, metadata, yug_id, "approve")
            assert stale.value.code == "CAMPAIGN_RELEASE_INVALID"
            job.active_version_id = variant.source_version_id
            variant.storage_key = f"{ws_id}/{variant.target_id}"
            store_file(conf, variant.storage_key, l1_mp4, expected_sha256=l1_sha)
            variant.qa_json = {"passed": True, "publication_blockers": []}
            session.flush()
            with pytest.raises(Error) as stale_cover:
                approve_delivery_variant(
                    session, conf, variant=variant, actor=session.get(User, yug_id), asset_hash=l1_sha,
                    metadata=metadata, metadata_sha256=None, account_id=yt_id, cover_sha256="0"*64,
                    confirm_publish_policy=True, comments="Old preview", idempotency_key="stale-cover",
                )
            assert stale_cover.value.code == "APPROVAL_STALE"
            approval = approve_delivery_variant(
                session, conf, variant=variant, actor=session.get(User, yug_id), asset_hash=l1_sha,
                metadata=metadata, metadata_sha256=None, account_id=yt_id, cover_sha256=cover_hash,
                confirm_publish_policy=True, comments="Isolated fixture", idempotency_key="approve-e2e",
            )
            assert approval.reviewer_id == yug_id and approval.revoked_at is None
            session.flush()
            with pytest.raises(Error):
                guard_variant(session, variant, yt_id, metadata | {"caption": "changed"}, yug_id, "enqueue")
            guard_variant(session, variant, yt_id, metadata, yug_id, "enqueue")
            guard_variant(session, variant, yt_id, metadata, yug_id, "dispatch")
            variant.cover_sha256 = "f"*64
            with pytest.raises(Error):
                guard_variant(session, variant, yt_id, metadata, yug_id, "dispatch")
            from studio.db import OutboxMessage, Publication, Review
            from studio.release_reservations import cancel_release_reservation

            session.refresh(res_row)
            review = Review(job_id=master_id, workspace_id=ws_id, version_id=variant.source_version_id,
                            reviewer_id=yug_id, decision="approved", asset_hash=variant.media_sha256,
                            comments="", idempotency_key="recall", request_hash=l1_sha)
            message = OutboxMessage(workspace_id=ws_id, operation_type="publish", aggregate_id="pub-fixture",
                                    idempotency_key="recall", payload_hash=l1_sha)
            session.add_all([review, message])
            session.flush()
            pub = Publication(id="pub-fixture", workspace_id=ws_id, job_id=master_id, version_id=variant.source_version_id,
                              review_id=review.id, account_id=yt_id, user_id=yug_id, delivery_variant_id=variant.id,
                              outbox_message_id=message.id, asset_hash=variant.media_sha256, metadata_hash=l1_sha,
                              idempotency_key="recall", request_hash=l1_sha, status="scheduled",
                              scheduled_at=res_row.scheduled_at_utc, lease_owner="worker")
            variant.status = "scheduled"
            session.add(pub)
            session.flush()
            recall = dict(workspace_id=ws_id, reservation_id=res_row.id, expected_revision=res_row.revision)
            with pytest.raises(Error, match="dispatch"):
                cancel_release_reservation(session, **recall)
            assert review.revoked_at is None and message.status == "pending"
            pub.lease_owner = None
            session.flush()
            from studio.release_reservations import edit_release_reservation

            # Exercise rescheduling and cancellation independently against the same unsent slot.
            with session.begin_nested() as trial:
                edited = edit_release_reservation(session, **recall, new_scheduled_at="2026-12-23T01:00:00+05:30")
                assert edited.status == "held" and not edited.approval_hash
                assert approval.revoked_at and pub.status == message.status == "canceled"
                trial.rollback()
            assert cancel_release_reservation(session, **recall).status == "cancelled"
            assert pub.status == message.status == "canceled"
            assert approval.revoked_at
            assert review.revoked_at and variant.status == "ready_for_approval"
            with pytest.raises(Error):
                cancel_release_reservation(session, **recall)
            record_creative_release(
                session,
                workspace_id=ws_id,
                campaign_id=camp_id,
                creative_key="L1",
                released_at_utc="2026-12-19T12:00:00+00:00",
                bank_id="L1",
                pillar=2,
                platform_receipt={"platform": "youtube", "id": "offline-yt-l1"},
            )

        ledger = DistributionLedger()
        target = ledger.register_target(
            release_id="e2e-l1",
            account_id=yt_id,
            remote_account_id="UC_ULTRION_OFFLINE",
            platform="youtube",
            surface="standard",
            format_kind="long",
            payload_hash=l1_sha,
            requested_visibility="private",
        )
        ledger.dispatch_target(target, auth_active=True, upload_fn=lambda _r: {"remote_post_id": "offline-yt-l1", "visibility": "private"})
        assert target.overall_status == "completed"

        enq = client.post(
            f"/api/v1/campaigns/{camp_id}/enquiries",
            json={
                "contact_ref": "lead-e2e-001",
                "received_at_iso": "2026-12-23T11:00:00+05:30",
                "primary_creative_key": "L1",
                "primary_pillar": 2,
                "attribution_confidence": "direct",
                "booking_ref": "bk-e2e-1",
                "booking_status": "booked",
            },
            headers=headers | {"Idempotency-Key": "e2e-enq-1"},
        )
        assert enq.status_code == 201
        import json

        original = json.loads(enq.request.content)
        replay = client.post(f"/api/v1/campaigns/{camp_id}/enquiries", json=original,
                             headers=headers | {"Idempotency-Key": "e2e-enq-1"})
        assert replay.json()["data"] == enq.json()["data"]
        conflict = client.post(f"/api/v1/campaigns/{camp_id}/enquiries",
                               json=original | {"contact_ref": "different"},
                               headers=headers | {"Idempotency-Key": "e2e-enq-1"})
        assert conflict.status_code == 409
        weekly = client.get(
            f"/api/v1/campaigns/{camp_id}/weekly?start_ist=2026-12-21T00:00:00&end_ist=2026-12-27T23:59:59"
        ).json()["data"]
        assert weekly["enquiries"]["total"] == 1
        assert weekly["calls_booked"]["unique_count"] == 1
        assert weekly["inventory"]["distinct_released_creatives"] == 1

        # Zero live jobs queued or created under STUDIO_NO_SPEND=1
        with db(conf) as session:
            assert [(row.id, row.status) for row in session.query(Job)] == [(master_id, "review")]
