"""P2 tests: Ultrion Tech campaign bank seed, immutable revisions, import preview/apply, and draft preparation."""

from __future__ import annotations

import copy

from fastapi.testclient import TestClient
from studio.api import create_app
from studio.campaigns import load_seed
from studio.config import Config
from studio.db import Job, bootstrap, create_schema, db


def _setup(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_NO_SPEND", "1")
    monkeypatch.delenv("STUDIO_ENABLE_LONG_PROGRAMS", raising=False)
    conf = Config(data_dir=tmp_path, permit_http=True, database_url="")
    create_schema(conf)
    slug_a = bootstrap(conf, "Ultrion Workspace", "yug@ultrion.test", "correct-horse-battery-staple!")
    slug_b = bootstrap(conf, "Other Workspace", "other@example.test", "another-strong-passphrase-123!")
    return conf, slug_a, slug_b


def test_seed_inventory_modes_and_exceptions():
    seed = load_seed()
    ideas = seed["ideas"]
    assert len(ideas) == 48
    shorts = [i for i in ideas if i["format"] == "short"]
    longs = [i for i in ideas if i["format"] == "long"]
    assert len(shorts) == 40
    assert len(longs) == 8

    by_pillar = {p: sorted(i["bank_id"] for i in ideas if i["pillar"] == p) for p in (1, 2, 3, 4)}
    assert by_pillar[1] == sorted([f"S{n}" for n in range(1, 15)] + ["L3", "L4"])
    assert by_pillar[2] == sorted([f"S{n}" for n in range(15, 25)] + ["L1", "L2"])
    assert by_pillar[3] == sorted([f"S{n}" for n in range(25, 33)] + ["L5", "L6"])
    assert by_pillar[4] == sorted([f"S{n}" for n in range(33, 41)] + ["L7", "L8"])

    by_id = {i["bank_id"]: i for i in ideas}
    scripts = sorted(i["bank_id"] for i in ideas if i["source_mode"] == "script")
    outlines = sorted(i["bank_id"] for i in ideas if i["source_mode"] == "outline")
    briefs = [i["bank_id"] for i in ideas if i["source_mode"] == "brief_only"]
    assert scripts == ["S1", "S15", "S2", "S25", "S33"]
    assert outlines == ["L1"]
    assert len(briefs) == 42

    # Exceptions
    assert by_id["S2"]["cta_kind"] == "comment"
    assert "comments" in by_id["S2"]["explicit_cta"].lower()
    assert by_id["S15"]["cta_kind"] == "save"
    assert "save" in by_id["S15"]["explicit_cta"].lower()
    assert by_id["S33"]["cta_kind"] == "team"
    assert "TEAM" in by_id["S33"]["explicit_cta"]
    assert by_id["L1"]["cta_kind"] == "process_or_email"
    assert "PROCESS" in by_id["L1"]["explicit_cta"] and "contact@ultriontech.com" in by_id["L1"]["explicit_cta"]
    assert by_id["S25"]["required_footage"] is True

    # Negative control: S3 has no supplied script
    assert by_id["S3"]["source_mode"] == "brief_only"
    assert by_id["S3"]["supplied_voiceover"] is None
    assert by_id["S3"]["social_copy"] is None

    # All related_ids resolve
    for idea in ideas:
        for ref in idea["related_ids"]:
            assert ref in by_id


def test_import_idempotency_revisions_conflicts_prepare_and_tenant_isolation(tmp_path, monkeypatch):
    conf, slug_a, slug_b = _setup(tmp_path, monkeypatch)
    headers = {"X-Studio-Request": "1"}
    app = create_app(conf)

    with TestClient(app) as client_a, TestClient(app) as client_b:
        assert client_a.post(
            "/api/v1/auth/login",
            json={"workspace": slug_a, "email": "yug@ultrion.test", "password": "correct-horse-battery-staple!"},
            headers=headers,
        ).status_code == 200
        assert client_b.post(
            "/api/v1/auth/login",
            json={"workspace": slug_b, "email": "other@example.test", "password": "another-strong-passphrase-123!"},
            headers=headers,
        ).status_code == 200

        # Create campaign (no hard-coded approver or reply owner)
        c_res = client_a.post(
            "/api/v1/campaigns",
            json={
                "campaign_key": "ultrion-tech-v1",
                "name": "Ultrion Tech",
                "audience": "Owners, operations heads and finance heads in India.",
                "brand_name": "Ultrion Tech",
                "logo_requirement": "Keep the logo black, as on the website.",
            },
            headers=headers | {"Idempotency-Key": "create-camp-1"},
        )
        assert c_res.status_code == 201, c_res.text
        camp = c_res.json()["data"]
        assert camp["region"] == "IN"
        assert camp["timezone"] == "Asia/Kolkata"
        assert camp["approver_user_id"] is None
        assert camp["reply_owner_user_id"] is None
        camp_id = camp["id"]

        # Cross-workspace isolation
        assert client_b.get(f"/api/v1/campaigns/{camp_id}").status_code == 404
        assert client_b.get(f"/api/v1/campaigns/{camp_id}/ideas").status_code == 404

        # Preview then apply import
        prev1 = client_a.post(f"/api/v1/campaigns/{camp_id}/ideas/import", json={"mode": "preview"}, headers=headers)
        assert prev1.status_code == 200
        p1 = prev1.json()["data"]
        assert len(p1["added"]) == 48

        # Wrong preview digest rejected
        bad_apply = client_a.post(
            f"/api/v1/campaigns/{camp_id}/ideas/import",
            json={"mode": "apply", "preview_digest": "0" * 64},
            headers=headers | {"Idempotency-Key": "imp-bad"},
        )
        assert bad_apply.status_code == 409

        app1 = client_a.post(
            f"/api/v1/campaigns/{camp_id}/ideas/import",
            json={"mode": "apply", "preview_digest": p1["preview_digest"]},
            headers=headers | {"Idempotency-Key": "imp-1"},
        )
        assert app1.status_code == 200, app1.text
        assert len(app1.json()["data"]["created_or_updated"]) == 48

        # Re-importing identical seed creates zero duplicates and zero new revisions
        prev2 = client_a.post(f"/api/v1/campaigns/{camp_id}/ideas/import", json={"mode": "preview"}, headers=headers)
        p2 = prev2.json()["data"]
        assert p2["added"] == []
        assert len(p2["identical"]) == 48
        app2 = client_a.post(
            f"/api/v1/campaigns/{camp_id}/ideas/import",
            json={"mode": "apply", "preview_digest": p2["preview_digest"]},
            headers=headers | {"Idempotency-Key": "imp-2"},
        )
        assert app2.status_code == 200
        assert app2.json()["data"]["created_or_updated"] == []

        # List filters
        all_ideas = client_a.get(f"/api/v1/campaigns/{camp_id}/ideas").json()["data"]
        assert len(all_ideas) == 48
        by_bank = {i["bank_id"]: i for i in all_ideas}
        p3_ideas = client_a.get(f"/api/v1/campaigns/{camp_id}/ideas?pillar=3").json()["data"]
        assert len(p3_ideas) == 10
        assert all(i["evidence_status"] == "awaiting_footage" for i in p3_ideas)

        # Cross-workspace idea lookup reveals no data
        assert client_b.get(f"/api/v1/ideas/{by_bank['S1']['id']}").status_code == 404

        # One changed row in seed creates exactly one new revision
        mutated_seed = copy.deepcopy(load_seed())
        for row in mutated_seed["ideas"]:
            if row["bank_id"] == "S4":
                row["main_point"] = "Updated guidance: good search needs clear names, one place, and right access."
        prev3 = client_a.post(
            f"/api/v1/campaigns/{camp_id}/ideas/import",
            json={"mode": "preview", "seed": mutated_seed},
            headers=headers,
        )
        p3 = prev3.json()["data"]
        assert p3["changed_source"] == ["S4"]
        assert len(p3["identical"]) == 47
        app3 = client_a.post(
            f"/api/v1/campaigns/{camp_id}/ideas/import",
            json={"mode": "apply", "preview_digest": p3["preview_digest"], "seed": mutated_seed},
            headers=headers | {"Idempotency-Key": "imp-3"},
        )
        assert app3.status_code == 200
        assert app3.json()["data"]["created_or_updated"] == ["S4"]

        # Local edit protects against overwrite conflict and rejects stale expected_revision
        s1_id = by_bank["S1"]["id"]
        edit1 = client_a.patch(
            f"/api/v1/ideas/{s1_id}",
            json={"expected_revision": 1, "changes": {"main_point": "Local editor tweak"}},
            headers=headers | {"Idempotency-Key": "edit-s1-1"},
        )
        assert edit1.status_code == 200
        assert edit1.json()["data"]["current_revision_number"] == 2
        assert len(edit1.json()["data"]["revisions"]) == 2
        assert edit1.json()["data"]["original_revision"]["payload"]["main_point"] == "Start with the copying work, not with a tool."

        stale_edit = client_a.patch(
            f"/api/v1/ideas/{s1_id}",
            json={"expected_revision": 1, "changes": {"main_point": "Should fail"}},
            headers=headers | {"Idempotency-Key": "edit-s1-stale"},
        )
        assert stale_edit.status_code == 409

        # Source import with changed S1 reports conflict with local edit and does not overwrite
        conflict_seed = copy.deepcopy(mutated_seed)
        for row in conflict_seed["ideas"]:
            if row["bank_id"] == "S1":
                row["main_point"] = "Upstream overwrite attempt"
        prev4 = client_a.post(
            f"/api/v1/campaigns/{camp_id}/ideas/import",
            json={"mode": "preview", "seed": conflict_seed},
            headers=headers,
        )
        p4 = prev4.json()["data"]
        assert p4["conflicts_with_local_edit"] == ["S1"]
        app4 = client_a.post(
            f"/api/v1/campaigns/{camp_id}/ideas/import",
            json={"mode": "apply", "preview_digest": p4["preview_digest"], "seed": conflict_seed},
            headers=headers | {"Idempotency-Key": "imp-4"},
        )
        assert app4.status_code == 200
        assert app4.json()["data"]["skipped_conflicts"] == ["S1"]
        s1_after = client_a.get(f"/api/v1/ideas/{s1_id}").json()["data"]
        assert s1_after["payload"]["main_point"] == "Local editor tweak"

        # Prepare S2 (explicit comment CTA), S3 (brief_only), S25 (blocked awaiting footage), L1 (390s outline)
        prep_s2 = client_a.post(f"/api/v1/ideas/{by_bank['S2']['id']}/prepare", headers=headers).json()["data"]
        assert prep_s2["cta"]["source"] == "explicit_copy"
        assert "comments" in prep_s2["cta"]["text"].lower()
        assert prep_s2["draft_only"] is True
        assert prep_s2["grants_release_authority"] is False

        prep_s3 = client_a.post(f"/api/v1/ideas/{by_bank['S3']['id']}/prepare", headers=headers).json()["data"]
        assert prep_s3["source_mode"] == "brief_only"
        assert prep_s3["supplied_voiceover"] is None
        assert prep_s3["cta"]["source"] == "pillar_default"

        prep_s25 = client_a.post(f"/api/v1/ideas/{by_bank['S25']['id']}/prepare", headers=headers).json()["data"]
        assert prep_s25["status"] == "blocked_awaiting_footage"
        assert prep_s25["missing_requirements"]

        prep_l1 = client_a.post(f"/api/v1/ideas/{by_bank['L1']['id']}/prepare", headers=headers).json()["data"]
        assert prep_l1["format"] == "long"
        assert prep_l1["duration_seconds"] == 390
        assert prep_l1["aspect_ratio"] == "16:9"
        assert prep_l1["cta"]["source"] == "explicit_copy"

        # 5-item batch draft preparation returns totals without creating any Jobs
        batch = client_a.post(
            f"/api/v1/campaigns/{camp_id}/ideas/prepare-batch",
            json={"idea_ids": [by_bank[k]["id"] for k in ("S1", "S2", "S15", "S25", "S33")]},
            headers=headers,
        )
        assert batch.status_code == 200
        bdata = batch.json()["data"]
        assert bdata["count"] == 5
        assert bdata["draft_only"] is True
        assert bdata["grants_generation_authority"] is False
        assert bdata["grants_release_authority"] is False
        assert bdata["total_expected_usd"] >= 0

        # Zero jobs created by import or preparation
        with db(conf) as session:
            assert session.query(Job).count() == 0
