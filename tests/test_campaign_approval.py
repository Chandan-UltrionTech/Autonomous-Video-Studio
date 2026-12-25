"""P5 tests: Yug's approver policy, thumbnail/account/payload binding, and policy invalidation."""

from __future__ import annotations

import hashlib

import pytest
from studio.campaigns import create_campaign
from studio.config import Config
from studio.contracts import Error
from studio.db import Account, Campaign, User, Workspace, bootstrap, create_schema, db
from studio.release_reservations import (
    release_payload_hash,
    reserve_release_slot,
    update_campaign_policy,
    verify_campaign_release_guard,
)


def _setup(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_NO_SPEND", "1")
    conf = Config(data_dir=tmp_path, permit_http=True, database_url="")
    create_schema(conf)
    bootstrap(conf, "Ultrion Release", "admin@ultrion.test", "correct-horse-battery-staple!")
    with db(conf, write=True) as session:
        ws = session.query(Workspace).first()
        admin = session.query(User).first()
        yug = User(
            workspace_id=ws.id,
            email="yug@ultrion.test",
            password_hash="not-used-in-guard-test",
            roles=["reviewer"],
        )
        session.add(yug)
        acc = Account(
            workspace_id=ws.id,
            platform="youtube",
            remote_account_id="UC_ULTRION_OFFICIAL",
            name="Ultrion Tech YouTube",
            status="ready",
            encrypted="dummy-encrypted",
            daily_publish_cap=1,
        )
        session.add(acc)
        camp = create_campaign(
            session,
            ws.id,
            campaign_key="ultrion-tech-v1",
            name="Ultrion Tech",
            audience="India SME owners",
            brand_name="Ultrion Tech",
        )
        session.flush()
        return conf, ws.id, admin.id, yug.id, acc.id, camp.id


def test_approver_binding_thumbnail_invalidation_and_remote_account_mismatch(tmp_path, monkeypatch):
    conf, ws_id, admin_id, yug_id, acc_id, camp_id = _setup(tmp_path, monkeypatch)

    with db(conf, write=True) as session:
        camp = session.get(Campaign, camp_id)
        acc = session.get(Account, acc_id)
        # No approver configured -> fail closed (never fall back to first admin!)
        res = reserve_release_slot(
            session,
            workspace_id=ws_id,
            campaign_id=camp_id,
            account_id=acc_id,
            variant_id="var-l1-yt",
            scheduled_at="2026-12-23T18:30:00+05:30",
        )
        media_sha = hashlib.sha256(b"l1-master").hexdigest()
        thumb_sha = hashlib.sha256(b"thumb-v1").hexdigest()
        h = release_payload_hash(
            variant_id="var-l1-yt",
            media_sha256=media_sha,
            metadata={"title": "L1", "caption": "Pick your first AI project"},
            thumbnail_sha256=thumb_sha,
            account_id=acc_id,
            remote_account_id="UC_ULTRION_OFFICIAL",
            surface="standard",
            visibility="private",
            scheduled_at_utc=res.scheduled_at_utc,
            policy_revision=camp.policy_revision,
            reservation_id=res.id,
        )
        res.approval_hash = h
        session.flush()

        with pytest.raises(Error) as exc:
            verify_campaign_release_guard(
                session,
                workspace_id=ws_id,
                campaign=camp,
                actor_id=admin_id,
                actor_roles=["admin", "reviewer"],
                account=acc,
                reservation=res,
                payload_hash=h,
            )
        assert exc.value.code == "APPROVER_NOT_CONFIGURED"

        # Non-admin cannot change campaign policy
        with pytest.raises(Error) as exc:
            update_campaign_policy(
                session,
                workspace_id=ws_id,
                campaign=camp,
                actor_roles=["reviewer"],
                approver_user_id=yug_id,
            )
        assert exc.value.code == "FORBIDDEN"

        # Admin configures Yug + allowlisted account -> policy_revision increments & invalidates pending hold
        update_campaign_policy(
            session,
            workspace_id=ws_id,
            campaign=camp,
            actor_roles=["admin"],
            approver_user_id=yug_id,
            allowed_account_ids=[acc_id],
        )
        assert camp.policy_revision == 2
        session.refresh(res)
        assert res.approval_hash is None

        # Reserve fresh under policy_revision=2
        res2 = reserve_release_slot(
            session,
            workspace_id=ws_id,
            campaign_id=camp_id,
            account_id=acc_id,
            variant_id="var-l1-yt-2",
            scheduled_at="2026-12-24T18:30:00+05:30",
        )
        h2 = release_payload_hash(
            variant_id="var-l1-yt-2",
            media_sha256=media_sha,
            metadata={"title": "L1", "caption": "Pick your first AI project"},
            thumbnail_sha256=thumb_sha,
            account_id=acc_id,
            remote_account_id="UC_ULTRION_OFFICIAL",
            surface="standard",
            visibility="private",
            scheduled_at_utc=res2.scheduled_at_utc,
            policy_revision=camp.policy_revision,
            reservation_id=res2.id,
        )
        res2.approval_hash = h2
        session.flush()

        # Admin who is NOT Yug is blocked even with reviewer role
        with pytest.raises(Error) as exc:
            verify_campaign_release_guard(
                session,
                workspace_id=ws_id,
                campaign=camp,
                actor_id=admin_id,
                actor_roles=["admin", "reviewer"],
                account=acc,
                reservation=res2,
                payload_hash=h2,
            )
        assert exc.value.code == "APPROVER_UNAUTHORIZED"

        # Yug with exact payload passes
        verify_campaign_release_guard(
            session,
            workspace_id=ws_id,
            campaign=camp,
            actor_id=yug_id,
            actor_roles=["reviewer"],
            account=acc,
            reservation=res2,
            payload_hash=h2,
        )

        # Changed thumbnail alone invalidates approval hash
        bad_thumb_h = release_payload_hash(
            variant_id="var-l1-yt-2",
            media_sha256=media_sha,
            metadata={"title": "L1", "caption": "Pick your first AI project"},
            thumbnail_sha256=hashlib.sha256(b"thumb-v2").hexdigest(),
            account_id=acc_id,
            remote_account_id="UC_ULTRION_OFFICIAL",
            surface="standard",
            visibility="private",
            scheduled_at_utc=res2.scheduled_at_utc,
            policy_revision=camp.policy_revision,
            reservation_id=res2.id,
        )
        with pytest.raises(Error) as exc:
            verify_campaign_release_guard(
                session,
                workspace_id=ws_id,
                campaign=camp,
                actor_id=yug_id,
                actor_roles=["reviewer"],
                account=acc,
                reservation=res2,
                payload_hash=bad_thumb_h,
            )
        assert exc.value.code == "APPROVAL_HASH_MISMATCH"

        # Reconnecting to a different remote account ID blocks release
        acc.remote_account_id = "UC_DIFFERENT_CHANNEL"
        session.flush()
        with pytest.raises(Error) as exc:
            verify_campaign_release_guard(
                session,
                workspace_id=ws_id,
                campaign=camp,
                actor_id=yug_id,
                actor_roles=["reviewer"],
                account=acc,
                reservation=res2,
                payload_hash=h2,
            )
        assert exc.value.code == "ACCOUNT_IDENTITY_CHANGED"

def test_campaign_slot_expiry_and_dispatch(tmp_path, monkeypatch):
    from studio.release_reservations import check_slot_phase

    conf, ws_id, _, _, acc_id, camp_id = _setup(tmp_path, monkeypatch)
    with db(conf, write=True) as session:
        res = reserve_release_slot(session, workspace_id=ws_id, campaign_id=camp_id,
                                   account_id=acc_id, variant_id="v",
                                   scheduled_at="2030-12-23T18:30:00+05:30")
        check_slot_phase(res, "approve")
        with pytest.raises(Error):
            check_slot_phase(res, "dispatch")
        res.expires_at = "2000-01-01T00:00:00+00:00"
        with pytest.raises(Error):
            check_slot_phase(res, "enqueue")
        res.status = "consumed"
        check_slot_phase(res, "dispatch")
        with pytest.raises(Error):
            check_slot_phase(res, "enqueue")
