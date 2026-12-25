"""Restart-safe, per-account distribution coordinator with independent thumbnail recovery.

Preserves direct YouTube/Instagram connectors. All real transport calls remain gated by STUDIO_NO_SPEND=1.
Tests exercise recovery transitions strictly via isolated transport fixtures.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from .contracts import Error, digest


@dataclass
class AccountReceipt:
    idempotency_key: str
    request_digest: str
    platform: str
    surface: str
    account_id: str
    remote_account_id: str
    requested_visibility: str
    format_kind: str
    thumbnail_sha256: str | None = None
    upload_status: str = "pending"          # pending | uploaded | unknown_outcome | failed | blocked
    processing_status: str = "pending"      # pending | ready | failed
    thumbnail_status: str = "not_required"  # not_required | pending | applied | failed
    metadata_status: str = "pending"        # pending | applied | failed
    observed_visibility: str | None = None
    remote_post_id: str | None = None
    remote_url: str | None = None
    resumable_ref: str | None = None
    blocking_reason: str | None = None
    next_safe_action: str | None = None
    overall_status: str = "pending"         # pending | partial | completed | hold_reconcile | visibility_mismatch | blocked_auth | disabled
    redacted_receipt: dict[str, Any] = field(default_factory=dict)

    def to_card(self) -> dict[str, Any]:
        return {
            "idempotency_key": self.idempotency_key,
            "platform": self.platform,
            "surface": self.surface,
            "account_id": self.account_id,
            "remote_account_id": self.remote_account_id,
            "upload_status": self.upload_status,
            "processing_status": self.processing_status,
            "thumbnail_status": self.thumbnail_status,
            "metadata_status": self.metadata_status,
            "requested_visibility": self.requested_visibility,
            "observed_visibility": self.observed_visibility,
            "remote_post_id": self.remote_post_id,
            "remote_url": self.remote_url,
            "overall_status": self.overall_status,
            "blocking_reason": self.blocking_reason,
            "next_safe_action": self.next_safe_action,
        }


class DistributionLedger:
    """Idempotent per-account release ledger ensuring no duplicate uploads or false public success."""

    def __init__(self):
        self._by_key: dict[str, AccountReceipt] = {}

    def register_target(
        self,
        *,
        release_id: str,
        account_id: str,
        remote_account_id: str,
        platform: str,
        surface: str,
        format_kind: str,
        payload_hash: str,
        requested_visibility: str,
        thumbnail_sha256: str | None = None,
    ) -> AccountReceipt:
        idem_key = digest({"release_id": release_id, "account_id": account_id})
        req_digest = digest(
            {
                "payload_hash": payload_hash,
                "remote_account_id": remote_account_id,
                "platform": platform,
                "surface": surface,
                "format_kind": format_kind,
                "requested_visibility": requested_visibility,
                "thumbnail_sha256": thumbnail_sha256,
            }
        )
        if idem_key in self._by_key:
            existing = self._by_key[idem_key]
            if existing.request_digest != req_digest:
                raise Error(
                    "IDEMPOTENCY_CONFLICT",
                    "Idempotency key already bound to a different release request.",
                    409,
                )
            return existing

        # Disable full-length Instagram delivery in ordinary campaign flow
        if platform == "instagram" and format_kind == "long":
            receipt = AccountReceipt(
                idempotency_key=idem_key,
                request_digest=req_digest,
                platform=platform,
                surface=surface,
                account_id=account_id,
                remote_account_id=remote_account_id,
                requested_visibility=requested_visibility,
                format_kind=format_kind,
                thumbnail_sha256=thumbnail_sha256,
                upload_status="blocked",
                overall_status="disabled",
                blocking_reason="Full-length Instagram delivery is disabled in ordinary campaign flow.",
                next_safe_action="Create an independent 30–60s 9:16 vertical cut for Instagram Reels.",
            )
            self._by_key[idem_key] = receipt
            return receipt

        receipt = AccountReceipt(
            idempotency_key=idem_key,
            request_digest=req_digest,
            platform=platform,
            surface=surface,
            account_id=account_id,
            remote_account_id=remote_account_id,
            requested_visibility=requested_visibility,
            format_kind=format_kind,
            thumbnail_sha256=thumbnail_sha256,
            thumbnail_status="pending" if thumbnail_sha256 else "not_required",
        )
        self._by_key[idem_key] = receipt
        return receipt

    def dispatch_target(
        self,
        receipt: AccountReceipt,
        *,
        auth_active: bool,
        upload_fn: Callable[[AccountReceipt], dict[str, Any]],
        thumbnail_fn: Callable[[AccountReceipt], dict[str, Any]] | None = None,
        reconcile_fn: Callable[[AccountReceipt], dict[str, Any] | None] | None = None,
    ) -> AccountReceipt:
        if receipt.overall_status == "disabled":
            return receipt
        if receipt.overall_status == "completed":
            return receipt
        if not auth_active:
            receipt.upload_status = "blocked" if not receipt.remote_post_id else receipt.upload_status
            receipt.overall_status = "blocked_auth"
            receipt.blocking_reason = f"Authorization for {receipt.platform} account {receipt.remote_account_id} was revoked or disconnected."
            receipt.next_safe_action = "Reconnect the matching account and retry only this target."
            return receipt

        # Step 1: Upload (or reconcile if outcome is unknown) — never blind second upload
        if receipt.upload_status == "unknown_outcome":
            reconciled = reconcile_fn(receipt) if reconcile_fn else None
            if reconciled and reconciled.get("remote_post_id"):
                receipt.remote_post_id = str(reconciled["remote_post_id"])
                receipt.observed_visibility = reconciled.get("visibility")
                receipt.remote_url = reconciled.get("url")
                receipt.upload_status = "uploaded"
                receipt.processing_status = "ready"
                receipt.metadata_status = "applied"
            else:
                receipt.overall_status = "hold_reconcile"
                receipt.blocking_reason = "Upload outcome is unknown and cannot be safely retried automatically."
                receipt.next_safe_action = "Verify remote channel state before clearing for retry."
                return receipt
        elif receipt.upload_status in ("pending", "failed", "blocked"):
            try:
                res = upload_fn(receipt)
            except TimeoutError:
                receipt.upload_status = "unknown_outcome"
                receipt.overall_status = "hold_reconcile"
                receipt.blocking_reason = "Worker interrupted or timed out after upload request before acknowledgement."
                receipt.next_safe_action = "Reconcile saved operation ID before attempting any upload."
                return receipt
            receipt.remote_post_id = str(res["remote_post_id"])
            receipt.resumable_ref = res.get("resumable_ref")
            receipt.observed_visibility = res.get("visibility")
            receipt.remote_url = res.get("url")
            receipt.upload_status = "uploaded"
            receipt.processing_status = res.get("processing_status", "ready")
            receipt.metadata_status = "applied"

        # Step 2: Independent custom thumbnail application (never re-uploads media!)
        if receipt.thumbnail_sha256 and receipt.thumbnail_status != "applied":
            if thumbnail_fn is None:
                receipt.thumbnail_status = "failed"
                receipt.overall_status = "partial"
                receipt.blocking_reason = "Thumbnail step not executed."
                receipt.next_safe_action = "Retry thumbnail application using existing video ID."
                return receipt
            try:
                t_res = thumbnail_fn(receipt)
                if t_res.get("applied"):
                    receipt.thumbnail_status = "applied"
                else:
                    raise RuntimeError("Thumbnail rejected")
            except Exception as exc:
                receipt.thumbnail_status = "failed"
                receipt.overall_status = "partial"
                receipt.blocking_reason = f"Custom thumbnail failed ({type(exc).__name__}); video upload preserved."
                receipt.next_safe_action = "Retry thumbnail only with approved hash and existing video ID."
                return receipt

        # Step 3: Strict visibility verification (never claim public success if remote returned private)
        if receipt.requested_visibility == "public" and receipt.observed_visibility != "public":
            receipt.overall_status = "visibility_mismatch"
            receipt.remote_url = None  # Never fabricate public URL
            receipt.blocking_reason = (
                f"Requested 'public' visibility but provider returned '{receipt.observed_visibility or 'unknown'}'."
            )
            receipt.next_safe_action = "Check platform audit/visibility restrictions before reporting completion."
            return receipt

        receipt.blocking_reason = None
        receipt.next_safe_action = None
        receipt.overall_status = "completed"
        receipt.redacted_receipt = {
            "remote_post_id": receipt.remote_post_id,
            "visibility": receipt.observed_visibility,
            "platform": receipt.platform,
            "thumbnail_applied": receipt.thumbnail_status == "applied",
        }
        return receipt


def account_card(row, platform, account_status, release, receipt):
    """Project one durable worker result. Never serialize encrypted upload state or raw errors."""
    done = row.status == "published"
    requested = release.get("privacy") if platform == "youtube" else "public"
    observed = receipt.get("observed_visibility")
    if observed not in ("private", "public", "unlisted"):
        observed = None
    mismatch = bool(observed and requested and observed != requested)
    cover = platform == "youtube" and bool(release.get("campaign_cover_sha256"))
    reason = action = None
    status = row.status
    if mismatch:
        status, reason, action = "visibility_mismatch", "Visibility differs from approval", "inspect_visibility"
    elif not done and account_status != "ready":
        status, reason, action = "blocked_auth", "Channel authorization unavailable", "reconnect"
    elif row.status in ("failed", "needs_reconciliation"):
        reason = "Release requires verification"
        action = "inspect_channel"
        if row.remote_post_id and row.retries < 8:
            action = "retry_thumbnail" if receipt.get("thumbnail_failed") and cover else "verify_existing"
        elif row.retries < 8 and platform == "instagram" and receipt == {"instagram_preflight_failed": True}:
            action = "retry_preflight"
        elif row.retries < 8 and (
            (platform == "youtube" and receipt.get("uri") and receipt.get("size"))
            or (platform == "instagram" and receipt.get("container_id") and not receipt.get("publish_dispatched_at"))
        ):
            action = "resume_receipt"
    return {
        "schema_version": "avs.account-card/1", "account_id": row.account_id, "platform": platform,
        "overall_status": status, "requested_visibility": requested, "observed_visibility": observed,
        "upload_status": "uploaded" if row.remote_post_id else (
            "unknown_outcome" if row.status == "needs_reconciliation" else row.status),
        "processing_status": "ready" if done or mismatch or receipt.get("thumbnail_failed") else "unconfirmed",
        "metadata_status": "verified" if platform == "youtube" and (done or receipt.get("thumbnail_failed")) else "unconfirmed",
        "thumbnail_status": ("not_required" if not cover else "applied" if receipt.get("cover_applied")
                             else "failed" if receipt.get("thumbnail_failed") else "pending"),
        "blocking_reason": reason, "next_safe_action": action,
        "remote_url": row.remote_url if done and not mismatch else None,
        "redacted_receipt": {"publication_id": row.id, "remote_post_id": row.remote_post_id},
    }


def publication_projection(session, conf, row, account):
    from .db import Review
    from .storage import decrypt

    review = session.get(Review, row.review_id)
    release = review.release if review and review.workspace_id == row.workspace_id else {}
    receipt = decrypt(conf, row.encrypted_upload) if row.encrypted_upload else {}
    card = account_card(row, account.platform, account.status, release or {}, receipt)
    return {"distribution": card, "remote_url": card["remote_url"], "delivery_variant_id": row.delivery_variant_id}
