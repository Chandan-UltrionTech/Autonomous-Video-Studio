"""Shared authorization and recovery policy for publication workers and routes."""

from sqlalchemy import select

from .contracts import Error, digest
from .db import DeliveryVariant, OutboxMessage, Publication, lock_row, now
from .storage import decrypt

ACTIVE_RELEASE = {"dispatching", "uploading", "processing", "needs_reconciliation"}


def freeze_release(publication, *, account, review, variant=None):
    return {
        "schema_version": "avs.publication-release/1",
        "version_id": publication.version_id,
        "asset_hash": publication.asset_hash,
        "account_id": publication.account_id,
        "remote_account_id": account.remote_account_id,
        "platform": account.platform,
        "scheduled_at": publication.scheduled_at,
        "review_id": review.id,
        "release_metadata_sha256": review.metadata_hash,
        "variant_metadata_sha256": variant.metadata_sha256 if variant else None,
        "variant_storage_key": variant.storage_key if variant else None,
    }


def verify_release(publication, *, account, review, variant=None):
    if digest(review.release) != publication.metadata_hash:
        raise Error("APPROVAL_STALE", "The queued release metadata no longer matches the approval.", 403)
    if publication.release_snapshot and publication.release_snapshot != freeze_release(
        publication, account=account, review=review, variant=variant,
    ):
        raise Error("APPROVAL_STALE", "The queued release snapshot no longer matches the approved target.", 403)


def ensure_variant_mutable(session, variant_id):
    releases = list(session.scalars(select(Publication).where(
        Publication.delivery_variant_id == variant_id,
    ).with_for_update()))
    if any(row.status in ACTIVE_RELEASE or (row.status == "failed" and row.encrypted_upload) for row in releases):
        raise Error("RELEASE_IN_PROGRESS", "Resolve the existing publication before editing the deliverable.", 409)


def retry_publication(session, config, row, platform):
    row = lock_row(session, Publication, row.id)
    if row.status not in {"failed", "needs_reconciliation"} or row.retries >= 8:
        raise Error("RETRY_UNAVAILABLE", "No safe retry is available for this publication.")
    from .db import Account, Job, JobIdeaLink
    from .workflow import authorize_release

    job = session.get(Job, row.job_id)
    if (job.config or {}).get("production_profile") or session.scalar(
        select(JobIdeaLink.id).where(JobIdeaLink.job_id == job.id)
    ):
        authorize_release(session, config, job, session.get(Account, row.account_id), row.scheduled_at, row)
    if row.remote_post_id:
        row.status = "processing"
    elif row.encrypted_upload:
        receipt = decrypt(config, row.encrypted_upload)
        if platform == "instagram" and receipt == {"instagram_preflight_failed": True}:
            account = session.get(Account, row.account_id)
            if not account or account.workspace_id != row.workspace_id or account.status != "ready":
                raise Error("INSTAGRAM_RECONNECT", "Reconnect the approved account first.", 409)
            row.encrypted_upload = None
            row.status = "scheduled" if row.scheduled_at else "queued"
        elif platform == "instagram" and receipt.get("container_id") and not receipt.get("publish_dispatched_at"):
            row.status = "uploading"
        elif platform == "youtube" and receipt.get("uri") and receipt.get("size"):
            row.status = "uploading"
        else:
            raise Error("RECONCILIATION_REQUIRED", "Check the connected channel for this release. Its receipt cannot safely resume an upload.", 409)
    else:
        raise Error("RECONCILIATION_REQUIRED", "A missing upload receipt requires channel reconciliation.", 409)
    row.next_at, row.error = now(), None
    if row.delivery_variant_id and (variant := session.get(DeliveryVariant, row.delivery_variant_id)):
        variant.status, variant.updated_at = row.status, now()
    if row.outbox_message_id and (outbox := session.get(OutboxMessage, row.outbox_message_id)):
        outbox.status, outbox.next_at, outbox.updated_at = "pending", row.next_at, now()
    return row
