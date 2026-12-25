"""P5 tests: IST timezone conversion, midnight local-day accounting, edits, cancellations, and claim races."""

from __future__ import annotations

import pytest
from studio.config import Config
from studio.contracts import Error
from studio.db import Account, User, Workspace, bootstrap, create_schema, db
from studio.release_reservations import (
    cancel_release_reservation,
    claim_release_reservation,
    edit_release_reservation,
    reserve_release_slot,
    resolve_slot_utc_and_local_date,
)


def _setup(tmp_path, monkeypatch):
    monkeypatch.setenv("STUDIO_NO_SPEND", "1")
    conf = Config(data_dir=tmp_path, permit_http=True, database_url="")
    create_schema(conf)
    bootstrap(conf, "Ultrion Slots", "owner@ultrion.test", "correct-horse-battery-staple!")
    with db(conf, write=True) as session:
        ws = session.query(Workspace).first()
        user = session.query(User).first()
        acc = Account(
            workspace_id=ws.id,
            platform="instagram",
            remote_account_id="IG_ULTRION_OFFICIAL",
            name="Ultrion Tech IG",
            status="ready",
            encrypted="dummy",
            daily_publish_cap=1,
        )
        session.add(acc)
        session.flush()
        return conf, ws.id, user.id, acc.id


def test_ist_conversion_and_midnight_local_day_boundary():
    utc_1830, day_1830 = resolve_slot_utc_and_local_date("2026-12-23T18:30:00+05:30", "Asia/Kolkata")
    assert utc_1830 == "2026-12-23T13:00:00+00:00"
    assert day_1830 == "2026-12-23"

    # 00:15 IST on Dec 23 is 18:45 UTC on Dec 22, but consumes local day 2026-12-23!
    utc_0015, day_0015 = resolve_slot_utc_and_local_date("2026-12-23T00:15:00+05:30", "Asia/Kolkata")
    assert utc_0015 == "2026-12-22T18:45:00+00:00"
    assert day_0015 == "2026-12-23"


def test_capacity_conflict_edit_revokes_approval_cancel_frees_capacity_and_single_claim_winner(tmp_path, monkeypatch):
    conf, ws_id, user_id, acc_id = _setup(tmp_path, monkeypatch)

    with db(conf, write=True) as session:
        r1 = reserve_release_slot(
            session,
            workspace_id=ws_id,
            campaign_id=None,
            account_id=acc_id,
            variant_id="var-s1-ig",
            scheduled_at="2026-12-23T00:15:00+05:30",
            daily_cap=1,
            created_by=user_id,
        )
        assert r1.scheduled_at_utc == "2026-12-22T18:45:00+00:00"
        assert r1.local_date == "2026-12-23"

        # Second reservation for same IST local day is rejected (even at a different hour!)
        with pytest.raises(Error) as exc:
            reserve_release_slot(
                session,
                workspace_id=ws_id,
                campaign_id=None,
                account_id=acc_id,
                variant_id="var-s2-ig",
                scheduled_at="2026-12-23T18:30:00+05:30",
                daily_cap=1,
            )
        assert exc.value.code == "SLOT_CONFLICT"

        # Set approval hash then edit time -> revokes approval hash and increments revision
        r1.approval_hash = "a" * 64
        session.flush()
        edited = edit_release_reservation(
            session,
            workspace_id=ws_id,
            reservation_id=r1.id,
            expected_revision=1,
            new_scheduled_at="2026-12-24T18:30:00+05:30",
        )
        assert edited.revision == 2
        assert edited.approval_hash is None
        assert edited.local_date == "2026-12-24"

        # Re-approve and claim once; second worker claim fails
        edited.approval_hash = "b" * 64
        session.flush()
        claimed = claim_release_reservation(
            session,
            workspace_id=ws_id,
            reservation_id=edited.id,
            expected_approval_hash="b" * 64,
        )
        assert claimed.status == "consumed"
        with pytest.raises(Error) as exc:
            claim_release_reservation(
                session,
                workspace_id=ws_id,
                reservation_id=edited.id,
                expected_approval_hash="b" * 64,
            )
        assert exc.value.code == "RESERVATION_CLAIM_DENIED"

        # Edit after claim fails safely
        with pytest.raises(Error) as exc:
            edit_release_reservation(
                session,
                workspace_id=ws_id,
                reservation_id=edited.id,
                expected_revision=claimed.revision,
                new_scheduled_at="2026-12-25T18:30:00+05:30",
            )
        assert exc.value.code == "RESERVATION_ALREADY_CLAIMED"

        # Cancel before claim frees capacity atomically
        r3 = reserve_release_slot(
            session,
            workspace_id=ws_id,
            campaign_id=None,
            account_id=acc_id,
            variant_id="var-s3-ig",
            scheduled_at="2026-12-25T18:30:00+05:30",
            daily_cap=1,
        )
        cancelled = cancel_release_reservation(
            session,
            workspace_id=ws_id,
            reservation_id=r3.id,
            expected_revision=1,
        )
        assert cancelled.status == "cancelled"
        r4 = reserve_release_slot(
            session,
            workspace_id=ws_id,
            campaign_id=None,
            account_id=acc_id,
            variant_id="var-s4-ig",
            scheduled_at="2026-12-25T18:30:00+05:30",
            daily_cap=1,
        )
        assert r4.status == "held"


def test_edit_cannot_steal_another_day_and_expired_hold_frees_capacity(tmp_path, monkeypatch):
    conf, ws, _, account = _setup(tmp_path, monkeypatch)
    with db(conf, write=True) as session:
        def hold(day):
            return reserve_release_slot(session, workspace_id=ws, campaign_id=None,
                                        account_id=account, variant_id=f"v{day}",
                                        scheduled_at=f"2030-01-{day}T08:00:00+05:30")
        first, other = hold(10), hold(11)
        with pytest.raises(Error) as conflict:
            edit_release_reservation(session, workspace_id=ws, reservation_id=first.id,
                                     expected_revision=1, new_scheduled_at="2030-01-11T12:00:00+05:30")
        assert conflict.value.code == "SLOT_CONFLICT"
        other.expires_at = "2000-01-01T00:00:00+00:00"
        session.flush()
        assert hold(11).id != other.id


def test_two_connection_slot_race(tmp_path, monkeypatch):
    import os
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from uuid import uuid4

    from sqlalchemy import text
    from sqlalchemy.engine import make_url
    from studio.db import engine

    dsn = os.getenv("STUDIO_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("Requires disposable PostgreSQL for concurrent connections")
    assert make_url(dsn).host in ("localhost", "127.0.0.1")
    monkeypatch.setenv("STUDIO_NO_SPEND", "1")
    conf = Config(data_dir=tmp_path, database_url=dsn, permit_http=True)
    create_schema(conf)
    slug = bootstrap(conf, "Race " + uuid4().hex[:10], "fixture@example.test", "local-only-password!")
    with db(conf, write=True) as session:
        ws = session.query(Workspace).filter_by(slug=slug).one()
        account = Account(workspace_id=ws.id, platform="instagram", remote_account_id="fixture",
                          name="fixture", status="ready", encrypted="fixture", daily_publish_cap=1)
        session.add(account)
        session.flush()
        ws_id, account_id = ws.id, account.id
    barrier = Barrier(2)

    def contend(index):
        try:
            with db(conf, write=True) as session:
                pid = session.scalar(text("SELECT pg_backend_pid()"))
                barrier.wait(timeout=10)
                reserve_release_slot(session, workspace_id=ws_id, campaign_id=None,
                                     account_id=account_id, variant_id=f"case{index}",
                                     scheduled_at=f"2031-02-03T1{index}:00:00+05:30")
            return pid, "held"
        except Error as exc:
            return pid, exc.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(contend, (1, 2)))
    assert len({pid for pid, _ in results}) == 2
    assert sorted(state for _, state in results) == ["SLOT_CONFLICT", "held"]
    engine(conf.dsn).dispose()
