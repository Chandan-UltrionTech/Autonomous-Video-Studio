"""Campaign approver policy, frozen IST release reservations, and shared release guard."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, update

from .contracts import Error, digest
from .db import Account, Campaign, ReleaseReservation, lock_row, now, uid

IST_TZ = "Asia/Kolkata"


def resolve_slot_utc_and_local_date(scheduled_at: str, display_timezone: str = IST_TZ) -> tuple[str, str]:
    """Parse an ISO timestamp and return (canonical UTC ISO, local YYYY-MM-DD in display_timezone)."""
    tz = ZoneInfo(display_timezone)
    dt = datetime.fromisoformat(scheduled_at.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    utc_dt = dt.astimezone(UTC)
    local_dt = utc_dt.astimezone(tz)
    return utc_dt.isoformat(), local_dt.date().isoformat()


def release_payload_hash(
    *,
    variant_id: str,
    media_sha256: str,
    metadata: dict[str, Any],
    thumbnail_sha256: str | None,
    account_id: str,
    remote_account_id: str,
    surface: str,
    visibility: str,
    scheduled_at_utc: str,
    policy_revision: int,
    reservation_id: str,
) -> str:
    """Bind reviewer approval to exact bytes, copy, thumbnail, destination, time, and policy revision."""
    return digest(
        {
            "version": "campaign-release/1.0",
            "variant_id": variant_id,
            "media_sha256": media_sha256,
            "metadata": metadata,
            "thumbnail_sha256": thumbnail_sha256,
            "account_id": account_id,
            "remote_account_id": remote_account_id,
            "surface": surface,
            "visibility": visibility,
            "scheduled_at_utc": scheduled_at_utc,
            "policy_revision": policy_revision,
            "reservation_id": reservation_id,
        }
    )


def update_campaign_policy(
    session,
    *,
    workspace_id: str,
    campaign: Campaign,
    actor_roles: list[str],
    approver_user_id: str | None = None,
    allowed_account_ids: list[str] | None = None,
    reply_owner_user_id: str | None = None,
    reply_backup_user_id: str | None = None,
    logo_changed: bool = False,
) -> Campaign:
    if "admin" not in actor_roles:
        raise Error("FORBIDDEN", "Only a workspace administrator can change campaign release policy.", 403)
    from .db import User

    if campaign.workspace_id != workspace_id:
        raise Error("NOT_FOUND", "Campaign not found.", 404)
    lock_row(session, Campaign, campaign.id)
    for user_id in (approver_user_id, reply_owner_user_id, reply_backup_user_id):
        if user_id is not None:
            user = session.get(User, user_id)
            if not user or user.workspace_id != workspace_id:
                raise Error("NOT_FOUND", "Workspace member not found.", 404)
            if user_id == approver_user_id and "reviewer" not in user.roles:
                raise Error("APPROVER_UNAUTHORIZED", "Choose a designated reviewer with the reviewer role.", 403)
    for account_id in allowed_account_ids or []:
        account = session.get(Account, account_id)
        if not account or account.workspace_id != workspace_id:
            raise Error("NOT_FOUND", "Workspace account not found.", 404)
    changed = logo_changed
    if approver_user_id is not None and approver_user_id != campaign.approver_user_id:
        campaign.approver_user_id = approver_user_id
        changed = True
    if allowed_account_ids is not None and list(allowed_account_ids) != list(campaign.allowed_account_ids or []):
        campaign.allowed_account_ids = list(allowed_account_ids)
        changed = True
    if reply_owner_user_id is not None:
        campaign.reply_owner_user_id = reply_owner_user_id
    if reply_backup_user_id is not None:
        campaign.reply_backup_user_id = reply_backup_user_id
    if changed:
        campaign.policy_revision += 1
        # Invalidate pending held approvals tied to the previous policy revision
        session.execute(
            update(ReleaseReservation)
            .where(
                ReleaseReservation.workspace_id == workspace_id,
                ReleaseReservation.campaign_id == campaign.id,
                ReleaseReservation.status == "held",
                ReleaseReservation.approval_hash.is_not(None),
            )
            .values(approval_hash=None, updated_at=now())
        )
    campaign.updated_at = now()
    session.flush()
    return campaign


def _check_capacity(session, account, utc, local_date, zone, cap, exclude=None, replacing=None):
    from .db import Publication

    active = list(session.scalars(select(ReleaseReservation).where(
        ReleaseReservation.account_id == account.id,
        ReleaseReservation.workspace_id == account.workspace_id,
        ReleaseReservation.id != exclude,
        (ReleaseReservation.status == "consumed") |
        ((ReleaseReservation.status == "held") & (ReleaseReservation.expires_at > now())),
    )))
    times = [r.scheduled_at_utc for r in active]
    claimed = {(r.variant_id, r.scheduled_at_utc) for r in active if r.status == "consumed"}
    for pub in session.scalars(select(Publication).where(
        Publication.account_id == account.id, Publication.workspace_id == account.workspace_id,
        Publication.scheduled_at.is_not(None), Publication.status != "canceled",
    )):
        if replacing and pub.id == replacing.id:
            continue
        instant, _ = resolve_slot_utc_and_local_date(pub.scheduled_at, zone)
        if (pub.delivery_variant_id, instant) not in claimed:
            times.append(instant)
    used = sum(resolve_slot_utc_and_local_date(t, zone)[1] == local_date for t in times)
    if used >= cap or utc in times:
        raise Error("SLOT_CONFLICT", f"No capacity at this time on {local_date} ({zone}).", 409)


def reserve_release_slot(
    session,
    *,
    workspace_id: str,
    campaign_id: str | None,
    account_id: str,
    variant_id: str,
    scheduled_at: str,
    display_timezone: str = IST_TZ,
    daily_cap: int = 1,
    created_by: str | None = None,
    ttl_minutes: int = 60,
) -> ReleaseReservation:
    """Atomically reserve an IST release slot under an account row lock."""
    account = lock_row(session, Account, account_id)
    if account is None or account.workspace_id != workspace_id:
        raise Error("NOT_FOUND", "Publishing account not found.", 404)
    if campaign_id:
        camp = session.get(Campaign, campaign_id)
        if camp is None or camp.workspace_id != workspace_id:
            raise Error("NOT_FOUND", "Campaign not found.", 404)
        if camp.allowed_account_ids and account.id not in camp.allowed_account_ids:
            raise Error(
                "ACCOUNT_NOT_ALLOWLISTED",
                "This publishing account is not allowlisted for the campaign.",
                403,
            )

    utc_iso, local_date = resolve_slot_utc_and_local_date(scheduled_at, display_timezone)
    effective_cap = int(account.daily_publish_cap or daily_cap)
    _check_capacity(session, account, utc_iso, local_date, display_timezone, effective_cap)

    expires = (datetime.now(UTC) + timedelta(minutes=ttl_minutes)).isoformat()
    policy_rev = None
    if campaign_id:
        camp = session.get(Campaign, campaign_id)
        policy_rev = camp.policy_revision if camp else None

    row = ReleaseReservation(
        id=uid(),
        workspace_id=workspace_id,
        campaign_id=campaign_id,
        account_id=account.id,
        expected_remote_account_id=account.remote_account_id,
        variant_id=variant_id,
        scheduled_at_utc=utc_iso,
        display_timezone=display_timezone,
        local_date=local_date,
        status="held",
        revision=1,
        approval_hash=None,
        policy_revision=policy_rev,
        expires_at=expires,
        created_by=created_by,
        created_at=now(),
        updated_at=now(),
    )
    session.add(row)
    session.flush()
    return row


def _pending_publication(session, res, revision):
    """Take the same publication row lock as the worker. Only unsent releases can be recalled."""
    from .db import Publication

    if res.status != "consumed" or res.revision != revision:
        return None
    pub = session.scalar(select(Publication).where(
        Publication.workspace_id == res.workspace_id, Publication.delivery_variant_id == res.variant_id,
        Publication.account_id == res.account_id, Publication.scheduled_at == res.scheduled_at_utc,
    ).with_for_update().execution_options(populate_existing=True))
    if not pub or pub.status not in {"queued", "scheduled"} or pub.lease_owner or pub.encrypted_upload or pub.remote_post_id:
        return None
    return pub


def _recall(session, res, pub):
    from .db import DeliveryApproval, DeliveryVariant, OutboxMessage, Review

    if pub:
        pub.status = "canceled"
        if pub.outbox_message_id:
            outbox = session.get(OutboxMessage, pub.outbox_message_id)
            if outbox:
                outbox.status, outbox.updated_at = "canceled", now()
        review = session.get(Review, pub.review_id)
        if review:
            review.revoked_at = now()
    for approval in session.scalars(select(DeliveryApproval).where(
        DeliveryApproval.variant_id == res.variant_id, DeliveryApproval.workspace_id == res.workspace_id,
        DeliveryApproval.revoked_at.is_(None)).with_for_update()):
        approval.revoked_at = now()
    session.execute(update(DeliveryVariant).where(
        DeliveryVariant.id == res.variant_id, DeliveryVariant.workspace_id == res.workspace_id,
        DeliveryVariant.status.in_(("approved", "scheduled", "queued"))).values(status="ready_for_approval"))


def edit_release_reservation(
    session,
    *,
    workspace_id: str,
    reservation_id: str,
    expected_revision: int,
    new_scheduled_at: str | None = None,
) -> ReleaseReservation:
    """Conditional edit before worker claim. Editing invalidates approval hash atomically."""
    res = lock_row(session, ReleaseReservation, reservation_id)
    if res is None or res.workspace_id != workspace_id:
        raise Error("NOT_FOUND", "Release reservation not found.", 404)
    pending = _pending_publication(session, res, expected_revision)
    if res.status != "held" and not pending:
        raise Error(
            "RESERVATION_ALREADY_CLAIMED",
            f"Reservation is '{res.status}' and can no longer be edited; reconcile in-flight dispatch instead.",
            409,
        )
    if res.revision != expected_revision:
        raise Error("REVISION_CONFLICT", "Reservation was modified concurrently.", 409)
    values: dict[str, Any] = {
        "status": "held",
        "approval_hash": None,  # Any edit revokes approval
        "revision": expected_revision + 1,
        "updated_at": now(),
    }
    if new_scheduled_at is not None:
        utc_iso, local_date = resolve_slot_utc_and_local_date(new_scheduled_at, res.display_timezone)
        account = lock_row(session, Account, res.account_id)
        if pending:
            values["expires_at"] = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
        else:
            check_slot_phase(res, "approve")
        _check_capacity(session, account, utc_iso, local_date, res.display_timezone,
                        int(account.daily_publish_cap or 1), exclude=res.id, replacing=pending)
        values["scheduled_at_utc"] = utc_iso
        values["local_date"] = local_date
    elif pending:
        raise Error("RESERVATION_TIME_REQUIRED", "Select a new release time.", 422)
    _recall(session, res, pending)
    result = session.execute(
        update(ReleaseReservation)
        .where(
            ReleaseReservation.id == reservation_id,
            ReleaseReservation.status == res.status,
            ReleaseReservation.revision == expected_revision,
        )
        .values(**values)
    )
    if result.rowcount != 1:
        raise Error("RESERVATION_RACE_LOST", "Worker claimed or modified this reservation concurrently.", 409)
    session.expire(res)
    return session.get(ReleaseReservation, reservation_id)


def cancel_release_reservation(
    session,
    *,
    workspace_id: str,
    reservation_id: str,
    expected_revision: int,
) -> ReleaseReservation:
    """Conditional cancel before worker claim; frees local-date capacity atomically."""
    res = lock_row(session, ReleaseReservation, reservation_id)
    if res is None or res.workspace_id != workspace_id:
        raise Error("NOT_FOUND", "Release reservation not found.", 404)
    pending = _pending_publication(session, res, expected_revision)
    if res.revision != expected_revision or (res.status != "held" and not pending):
        raise Error("RESERVATION_CANNOT_CANCEL", "The release has changed or dispatch has started.", 409)
    _recall(session, res, pending)
    result = session.execute(
        update(ReleaseReservation)
        .where(
            ReleaseReservation.id == reservation_id,
            ReleaseReservation.status == res.status,
            ReleaseReservation.revision == expected_revision,
        )
        .values(status="cancelled", approval_hash=None, revision=expected_revision + 1, updated_at=now())
    )
    if result.rowcount != 1:
        raise Error(
            "RESERVATION_CANNOT_CANCEL",
            "Reservation was already claimed or modified. Cannot cancel after worker handoff.",
            409,
        )
    session.expire(res)
    return session.get(ReleaseReservation, reservation_id)


def claim_release_reservation(
    session,
    *,
    workspace_id: str,
    reservation_id: str,
    expected_approval_hash: str,
) -> ReleaseReservation:
    """Atomic worker claim: exactly one worker can transition held -> consumed."""
    res = lock_row(session, ReleaseReservation, reservation_id)
    if res is None or res.workspace_id != workspace_id:
        raise Error("NOT_FOUND", "Release reservation not found.", 404)
    result = session.execute(
        update(ReleaseReservation)
        .where(
            ReleaseReservation.id == reservation_id,
            ReleaseReservation.status == "held",
            ReleaseReservation.approval_hash == expected_approval_hash,
            ReleaseReservation.expires_at > now(),
        )
        .values(status="consumed", revision=ReleaseReservation.revision + 1, updated_at=now())
    )
    if result.rowcount != 1:
        raise Error("RESERVATION_CLAIM_DENIED", "Reservation is already claimed, cancelled, or unapproved.", 409)
    session.expire(res)
    return session.get(ReleaseReservation, reservation_id)


def verify_campaign_release_guard(
    session,
    *,
    workspace_id: str,
    campaign: Campaign,
    actor_id: str,
    actor_roles: list[str],
    account: Account,
    reservation: ReleaseReservation,
    payload_hash: str,
    phase: str = "approve",
) -> None:
    """Shared fail-closed guard enforced at approval, enqueue, retry, and pre-dispatch boundaries."""
    if not campaign.approver_user_id:
        raise Error("APPROVER_NOT_CONFIGURED", "Campaign has no configured approver user ID.", 403)
    if "reviewer" not in actor_roles or actor_id != campaign.approver_user_id:
        raise Error(
            "APPROVER_UNAUTHORIZED",
            "Only the campaign's designated approver with reviewer role can authorize release.",
            403,
        )
    if not campaign.allowed_account_ids or account.id not in campaign.allowed_account_ids:
        raise Error("ACCOUNT_NOT_ALLOWLISTED", "Destination account is not allowlisted for this campaign.", 403)
    if account.remote_account_id != reservation.expected_remote_account_id:
        raise Error(
            "ACCOUNT_IDENTITY_CHANGED",
            "Destination remote account ID changed since reservation; fresh approval is required.",
            409,
        )
    if reservation.policy_revision != campaign.policy_revision:
        raise Error(
            "POLICY_REVISION_STALE",
            "Campaign release policy changed since this reservation was created; re-approve required.",
            409,
        )
    if reservation.status != ("consumed" if phase == "dispatch" else "held"):
        raise Error("RESERVATION_NOT_ACTIVE", f"Release reservation is '{reservation.status}'.", 409)
    if reservation.approval_hash != payload_hash:
        raise Error(
            "APPROVAL_HASH_MISMATCH",
            "Release payload, thumbnail, copy, or slot changed since approval.",
            409,
        )


def reservation_dict(res: ReleaseReservation) -> dict[str, Any]:
    return {
        "id": res.id,
        "workspace_id": res.workspace_id,
        "campaign_id": res.campaign_id,
        "account_id": res.account_id,
        "expected_remote_account_id": res.expected_remote_account_id,
        "variant_id": res.variant_id,
        "scheduled_at_utc": res.scheduled_at_utc,
        "display_timezone": res.display_timezone,
        "local_date": res.local_date,
        "status": res.status,
        "revision": res.revision,
        "approval_hash": res.approval_hash,
        "policy_revision": res.policy_revision,
        "expires_at": res.expires_at,
        "created_at": res.created_at,
        "updated_at": res.updated_at,
    }


def check_slot_phase(slot, phase):
    if phase == "dispatch":
        if slot.status != "consumed":
            raise Error("RESERVATION_NOT_CLAIMED", "No committed slot for this dispatch.", 409)
    elif (
        phase not in {"approve", "enqueue"}
        or slot.status != "held"
        or not slot.expires_at
        or datetime.fromisoformat(slot.expires_at) <= datetime.now(UTC)
    ):
        raise Error("RESERVATION_NOT_ACTIVE", "Reserve a fresh slot before approval.", 409)


def _link(session, job):
    from .db import JobIdeaLink

    link = session.scalar(select(JobIdeaLink).where(JobIdeaLink.job_id == job.id))
    revision = ((job.config or {}).get("production_profile") or {}).get("editorial_revision")
    if revision and (not link or link.idea_revision_id != revision):
        raise Error("CAMPAIGN_LINK_INVALID", "Campaign lineage requires reconciliation.", 409)
    return link


def reject_campaign_legacy_release(session, job):
    if _link(session, job):
        raise Error("CAMPAIGN_VARIANT_REQUIRED", "Review each reserved campaign destination independently.", 403)


def guard_variant(session, variant, account_id, metadata, reviewer_id, phase):
    from .db import CampaignIdea, Job, User, Version

    job = session.get(Job, variant.job_id)
    link = _link(session, job)
    if not link:
        return
    campaign = session.get(Campaign, link.campaign_id)
    account = session.get(Account, account_id) if account_id else None
    reviewer = session.get(User, reviewer_id)
    idea = session.get(CampaignIdea, link.idea_id)
    version = session.get(Version, variant.source_version_id)
    if (not all(row and row.workspace_id == job.workspace_id
                for row in (variant, link, campaign, account, reviewer, idea))
            or not version or version.job_id != job.id or job.active_version_id != version.id
            or account.platform != variant.platform or idea.campaign_id != campaign.id
            or idea.current_revision_id != link.idea_revision_id or idea.evidence_status == "skipped"
            or not account.remote_account_id or account.status != "ready"):
        raise Error("CAMPAIGN_RELEASE_INVALID", "Verify campaign, source, reviewer and account.", 403)
    scheduled = metadata.get("scheduled_at")
    if not scheduled or scheduled == "auto":
        raise Error("RESERVATION_REQUIRED", "Freeze a release time before approval.", 409)
    utc, _ = resolve_slot_utc_and_local_date(scheduled)
    slots = session.scalars(select(ReleaseReservation).where(
        ReleaseReservation.workspace_id == job.workspace_id,
        ReleaseReservation.campaign_id == campaign.id,
        ReleaseReservation.variant_id == variant.id,
        ReleaseReservation.account_id == account.id,
        ReleaseReservation.scheduled_at_utc == utc,
        ReleaseReservation.status == ("consumed" if phase == "dispatch" else "held"),
    ).with_for_update()).all()
    if len(slots) != 1:
        raise Error("RESERVATION_REQUIRED", "One matching destination reservation is required.", 409)
    slot = slots[0]
    check_slot_phase(slot, phase)
    payload = digest({
        "cover": variant.cover_sha256,
        "source": version.sha256, "revision": link.idea_revision_id, "reviewer": reviewer.id,
        "platform": variant.platform, "slot_revision": slot.revision - int(phase == "dispatch"),
        "release": release_payload_hash(
            variant_id=variant.id, media_sha256=variant.media_sha256, metadata=metadata,
            thumbnail_sha256=metadata.get("thumbnail_sha256"), account_id=account.id,
            remote_account_id=account.remote_account_id, surface=variant.surface,
            visibility=metadata.get("privacy", "private"), scheduled_at_utc=utc,
            policy_revision=campaign.policy_revision, reservation_id=slot.id,
        ),
    })
    if phase == "approve":
        if campaign.approver_user_id != reviewer.id or "reviewer" not in reviewer.roles:
            raise Error("APPROVER_UNAUTHORIZED", "The designated reviewer must approve this release.", 403)
        slot.approval_hash = payload
    verify_campaign_release_guard(
        session, workspace_id=job.workspace_id, campaign=campaign, actor_id=reviewer.id, actor_roles=reviewer.roles, account=account,
        reservation=slot, payload_hash=payload, phase=phase,
    )
    if phase == "enqueue":
        claim_release_reservation(session, workspace_id=job.workspace_id,
                                  reservation_id=slot.id, expected_approval_hash=payload)
