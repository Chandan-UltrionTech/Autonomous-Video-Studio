"""P6 tests: all 5 injected recovery conditions, idempotency conflict, and disabled long IG."""

from __future__ import annotations

import hashlib

import pytest
from studio.contracts import Error
from studio.distribution import DistributionLedger


def test_idempotency_conflict_and_long_instagram_disabled():
    ledger = DistributionLedger()
    r = ledger.register_target(
        release_id="rel-s1",
        account_id="acc-yt",
        remote_account_id="UC_ULTRION",
        platform="youtube",
        surface="shorts",
        format_kind="short",
        payload_hash="a" * 64,
        requested_visibility="private",
    )
    # Same key + same payload returns same receipt
    r_same = ledger.register_target(
        release_id="rel-s1",
        account_id="acc-yt",
        remote_account_id="UC_ULTRION",
        platform="youtube",
        surface="shorts",
        format_kind="short",
        payload_hash="a" * 64,
        requested_visibility="private",
    )
    assert r_same.idempotency_key == r.idempotency_key

    # Same key + changed payload raises IDEMPOTENCY_CONFLICT
    with pytest.raises(Error) as exc:
        ledger.register_target(
            release_id="rel-s1",
            account_id="acc-yt",
            remote_account_id="UC_ULTRION",
            platform="youtube",
            surface="shorts",
            format_kind="short",
            payload_hash="b" * 64,
            requested_visibility="private",
        )
    assert exc.value.code == "IDEMPOTENCY_CONFLICT"

    # Full-length Instagram disabled in ordinary campaign flow
    ig_long = ledger.register_target(
        release_id="rel-l1",
        account_id="acc-ig",
        remote_account_id="IG_ULTRION",
        platform="instagram",
        surface="reels",
        format_kind="long",
        payload_hash="c" * 64,
        requested_visibility="public",
    )
    assert ig_long.overall_status == "disabled"


def test_five_injected_distribution_failure_and_recovery_conditions():
    ledger = DistributionLedger()
    calls = {"yt_upload": 0, "ig_upload": 0, "yt_thumb": 0, "l1_upload": 0}

    # 1. YouTube succeeds, Instagram disconnects -> one saved YT ID; only IG resumes later
    yt = ledger.register_target(
        release_id="rel-s1",
        account_id="acc-yt",
        remote_account_id="UC_ULTRION",
        platform="youtube",
        surface="shorts",
        format_kind="short",
        payload_hash="1" * 64,
        requested_visibility="public",
    )
    ig = ledger.register_target(
        release_id="rel-s1",
        account_id="acc-ig",
        remote_account_id="IG_ULTRION",
        platform="instagram",
        surface="reels",
        format_kind="short",
        payload_hash="1" * 64,
        requested_visibility="public",
    )

    def yt_up(_r):
        calls["yt_upload"] += 1
        return {"remote_post_id": "yt-vid-123", "visibility": "public", "url": "https://youtube.com/shorts/yt-vid-123"}

    def ig_up(_r):
        calls["ig_upload"] += 1
        return {"remote_post_id": "ig-post-456", "visibility": "public", "url": "https://instagram.com/reel/ig-post-456"}

    ledger.dispatch_target(yt, auth_active=True, upload_fn=yt_up)
    ledger.dispatch_target(ig, auth_active=False, upload_fn=ig_up)
    assert yt.overall_status == "completed" and yt.remote_post_id == "yt-vid-123"
    assert ig.overall_status == "blocked_auth" and calls["ig_upload"] == 0

    # Reconnect IG and retry both -> YT is NOT uploaded again; IG succeeds once
    ledger.dispatch_target(yt, auth_active=True, upload_fn=yt_up)
    ledger.dispatch_target(ig, auth_active=True, upload_fn=ig_up)
    assert calls["yt_upload"] == 1
    assert calls["ig_upload"] == 1
    assert ig.overall_status == "completed"

    # 2. Crash after upload, before worker ack -> hold for reconciliation, no blind second upload
    crash_target = ledger.register_target(
        release_id="rel-crash",
        account_id="acc-yt",
        remote_account_id="UC_ULTRION",
        platform="youtube",
        surface="shorts",
        format_kind="short",
        payload_hash="2" * 64,
        requested_visibility="private",
    )
    crash_uploads = {"n": 0}

    def timeout_upload(_r):
        crash_uploads["n"] += 1
        raise TimeoutError("simulated crash before ack")

    ledger.dispatch_target(crash_target, auth_active=True, upload_fn=timeout_upload)
    assert crash_target.overall_status == "hold_reconcile"
    assert crash_uploads["n"] == 1

    # Reconcile recovers saved ID without calling upload_fn a second time
    ledger.dispatch_target(
        crash_target,
        auth_active=True,
        upload_fn=timeout_upload,
        reconcile_fn=lambda _r: {"remote_post_id": "yt-recovered-999", "visibility": "private"},
    )
    assert crash_uploads["n"] == 1
    assert crash_target.remote_post_id == "yt-recovered-999"
    assert crash_target.overall_status == "completed"

    # 3. Thumbnail fails after YouTube returns ID -> retry thumbnail ONLY with same video ID
    thumb_sha = hashlib.sha256(b"l1-thumb").hexdigest()
    l1 = ledger.register_target(
        release_id="rel-l1-yt",
        account_id="acc-yt",
        remote_account_id="UC_ULTRION",
        platform="youtube",
        surface="standard",
        format_kind="long",
        payload_hash="3" * 64,
        requested_visibility="public",
        thumbnail_sha256=thumb_sha,
    )

    def l1_up(_r):
        calls["l1_upload"] += 1
        return {"remote_post_id": "yt-l1-001", "visibility": "public", "url": "https://youtube.com/watch?v=yt-l1-001"}

    def thumb_fail_once(_r):
        calls["yt_thumb"] += 1
        if calls["yt_thumb"] == 1:
            raise RuntimeError("transient thumbnail error")
        return {"applied": True}

    ledger.dispatch_target(l1, auth_active=True, upload_fn=l1_up, thumbnail_fn=thumb_fail_once)
    assert l1.overall_status == "partial"
    assert l1.remote_post_id == "yt-l1-001"
    assert l1.thumbnail_status == "failed"

    ledger.dispatch_target(l1, auth_active=True, upload_fn=l1_up, thumbnail_fn=thumb_fail_once)
    assert calls["l1_upload"] == 1  # NO second video upload!
    assert calls["yt_thumb"] == 2
    assert l1.overall_status == "completed"
    assert l1.thumbnail_status == "applied"

    # 4. Provider returns private for requested public visibility -> visibility_mismatch hold, no public URL
    vis = ledger.register_target(
        release_id="rel-vis",
        account_id="acc-yt",
        remote_account_id="UC_ULTRION",
        platform="youtube",
        surface="standard",
        format_kind="long",
        payload_hash="4" * 64,
        requested_visibility="public",
    )
    ledger.dispatch_target(
        vis,
        auth_active=True,
        upload_fn=lambda _r: {"remote_post_id": "yt-priv-1", "visibility": "private", "url": "https://youtube.com/watch?v=yt-priv-1"},
    )
    assert vis.overall_status == "visibility_mismatch"
    assert vis.remote_url is None

    # 5. Authorization revoked after enqueue -> no dispatch, no secret leak
    revoked = ledger.register_target(
        release_id="rel-revoked",
        account_id="acc-ig",
        remote_account_id="IG_ULTRION",
        platform="instagram",
        surface="reels",
        format_kind="short",
        payload_hash="5" * 64,
        requested_visibility="public",
    )
    called = {"n": 0}
    ledger.dispatch_target(
        revoked,
        auth_active=False,
        upload_fn=lambda _r: (called.__setitem__("n", 1) or {"remote_post_id": "x"}),
    )
    assert revoked.overall_status == "blocked_auth"
    assert called["n"] == 0
    assert "token" not in (revoked.blocking_reason or "").lower()


def test_account_projection_holds_mismatch_without_disclosing_receipt():
    from types import SimpleNamespace

    from studio.distribution import account_card

    row = SimpleNamespace(status="needs_reconciliation", remote_post_id="video123", account_id="a",
                          remote_url="https://unsafe.test", id="pub", retries=1)
    card = account_card(row, "youtube", "ready", {"privacy": "public"},
                        {"observed_visibility": "private", "uri": "SECRET"})
    assert card["overall_status"] == "visibility_mismatch"
    assert card["remote_url"] is None and "SECRET" not in str(card)
    assert card["next_safe_action"] == "inspect_visibility"
