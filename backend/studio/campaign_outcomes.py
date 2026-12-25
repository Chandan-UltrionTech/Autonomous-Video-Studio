"""Manual enquiry register, IST working-day SLA, incident log, and Friday pillar report."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select

from .contracts import Error
from .db import (
    CampaignCreativeRelease,
    CampaignEnquiry,
    CampaignIncident,
    CampaignMetricSnapshot,
    now,
    uid,
)

RESPONDER_PROMPTS = (
    "Which video did you see?",
    "What does the process look like today?",
)


def compute_working_day_deadline(
    received_at_iso: str,
    *,
    tz_name: str = "Asia/Kolkata",
    workdays: tuple[int, ...] = (0, 1, 2, 3, 4),
    holidays: set[str] | None = None,
    start_hour: int = 9,
    end_hour: int = 18,
) -> str:
    """Compute a one-working-day response deadline in the given business calendar."""
    if not workdays or not set(workdays) <= set(range(7)) or not 0 <= start_hour < end_hour <= 23:
        raise Error("INVALID_CALENDAR", "Choose working days and valid opening and closing hours.", 422)
    tz = ZoneInfo(tz_name)
    hols = holidays or set()
    dt = datetime.fromisoformat(received_at_iso.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    local = dt.astimezone(tz)

    def is_working(d) -> bool:
        return d.weekday() in workdays and d.isoformat() not in hols

    # Advance to next working day if received on weekend/holiday or after business hours
    cur_date = local.date()
    if is_working(cur_date) and start_hour <= local.hour < end_hour:
        target_time = time(local.hour, local.minute, local.second)
        next_day = cur_date + timedelta(days=1)
    else:
        target_time = time(end_hour, 0, 0)
        next_day = cur_date + (timedelta(days=1) if (is_working(cur_date) and local.hour >= end_hour) else timedelta(days=0))
    while not is_working(next_day):
        next_day += timedelta(days=1)
    due_local = datetime.combine(next_day, target_time, tzinfo=tz)
    return due_local.astimezone(UTC).isoformat()


def record_creative_release(
    session,
    *,
    workspace_id: str,
    campaign_id: str,
    creative_key: str,
    bank_id: str | None = None,
    pillar: int | None = None,
    is_cut: bool = False,
    parent_creative_key: str | None = None,
    platform_receipt: dict[str, Any] | None = None,
    released_at_utc: str | None = None,
) -> CampaignCreativeRelease:
    """Group cross-posts under one creative key; count distinct standalone cuts once."""
    existing = session.scalar(
        select(CampaignCreativeRelease).where(
            CampaignCreativeRelease.workspace_id == workspace_id,
            CampaignCreativeRelease.campaign_id == campaign_id,
            CampaignCreativeRelease.creative_key == creative_key,
        )
    )
    if existing:
        if platform_receipt:
            receipts = list(existing.platform_receipts or [])
            if platform_receipt not in receipts:
                receipts.append(platform_receipt)
            existing.platform_receipts = receipts
        session.flush()
        return existing

    row = CampaignCreativeRelease(
        id=uid(),
        workspace_id=workspace_id,
        campaign_id=campaign_id,
        creative_key=creative_key,
        bank_id=bank_id,
        pillar=pillar,
        is_cut=is_cut,
        parent_creative_key=parent_creative_key,
        platform_receipts=[platform_receipt] if platform_receipt else [],
        released_at_utc=released_at_utc or now(),
        created_at=now(),
    )
    session.add(row)
    session.flush()
    return row


def record_verified_campaign_publication(session, publication, platform):
    """Only confirmed public receipts are eligible for the 15-creative review."""
    from .db import Campaign, CampaignIdea, CutSource, JobIdeaLink, Review, lock_row

    if publication.status != "published" or not publication.remote_post_id:
        return
    link = session.scalar(select(JobIdeaLink).where(
        JobIdeaLink.job_id == publication.job_id, JobIdeaLink.workspace_id == publication.workspace_id))
    if not link:
        return
    if platform == "youtube":
        review = session.get(Review, publication.review_id)
        if not review or review.release.get("privacy") != "public":
            return
    lock_row(session, Campaign, link.campaign_id)
    idea = session.get(CampaignIdea, link.idea_id)
    parent = session.scalar(select(CutSource.parent_version_id).where(
        CutSource.workspace_id == link.workspace_id, CutSource.child_version_id == publication.version_id))
    record_creative_release(
        session, workspace_id=link.workspace_id, campaign_id=link.campaign_id,
        creative_key=publication.version_id, bank_id=idea.bank_id, pillar=idea.pillar,
        is_cut=bool(parent), parent_creative_key=parent,
        platform_receipt={"platform": platform, "id": publication.remote_post_id},
    )


def record_enquiry(
    session,
    *,
    workspace_id: str,
    campaign_id: str,
    contact_ref: str,
    received_at_iso: str,
    owner_user_id: str | None = None,
    backup_user_id: str | None = None,
    primary_creative_key: str | None = None,
    primary_pillar: int | None = None,
    keyword_only: bool = False,
    attribution_confidence: str = "unknown",
    additional_touches: list[str] | None = None,
    booking_ref: str | None = None,
    booking_status: str | None = None,
    holidays: set[str] | None = None,
    tz_name: str = "Asia/Kolkata",
) -> CampaignEnquiry:
    from .db import Campaign, User

    campaign = session.get(Campaign, campaign_id)
    if not campaign or campaign.workspace_id != workspace_id:
        raise Error("NOT_FOUND", "Campaign not found.", 404)
    owner_user_id = owner_user_id or campaign.reply_owner_user_id
    backup_user_id = backup_user_id or campaign.reply_backup_user_id
    for member in [owner_user_id, backup_user_id]:
        if member and not session.scalar(select(User.id).where(User.id == member, User.workspace_id == workspace_id)):
            raise Error("NOT_FOUND", "Workspace member not found.", 404)
    calendar = (campaign.settings or {}).get("business_calendar") or {}
    if primary_creative_key and not keyword_only:
        released = session.scalar(select(CampaignCreativeRelease).where(
            CampaignCreativeRelease.workspace_id == workspace_id,
            CampaignCreativeRelease.campaign_id == campaign_id,
            CampaignCreativeRelease.creative_key == primary_creative_key))
        if not released:
            raise Error("UNKNOWN_CREATIVE", "Select a released creative or leave attribution unknown.", 422)
        primary_pillar = released.pillar
    # A PROCESS-only keyword message cannot distinguish Pillar 1 from Pillar 3.
    effective_pillar = None if keyword_only else primary_pillar
    effective_creative = None if keyword_only else primary_creative_key
    effective_confidence = "unknown" if (keyword_only or not effective_creative) else attribution_confidence

    try:
        dt = datetime.fromisoformat(received_at_iso.replace("Z", "+00:00"))
    except ValueError as exc:
        raise Error("INVALID_RECEIPT_TIME", "Provide a valid receipt time.", 422) from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(tz_name))
    received_utc = dt.astimezone(UTC).isoformat()
    if effective_creative and datetime.fromisoformat(released.released_at_utc) > dt:
        raise Error("UNKNOWN_CREATIVE", "The selected video was released after this enquiry.", 422)
    due_utc = compute_working_day_deadline(
        received_utc, tz_name=tz_name, holidays=holidays or set(calendar.get("holidays", [])),
        workdays=tuple(calendar.get("workdays", range(5))), start_hour=calendar.get("start_hour", 9),
        end_hour=calendar.get("end_hour", 18),
    )

    row = CampaignEnquiry(
        id=uid(),
        workspace_id=workspace_id,
        campaign_id=campaign_id,
        contact_ref=contact_ref,
        received_at_utc=received_utc,
        owner_user_id=owner_user_id,
        backup_user_id=backup_user_id,
        reply_due_utc=due_utc,
        first_replied_at_utc=None,
        primary_creative_key=effective_creative,
        primary_pillar=effective_pillar,
        attribution_confidence=effective_confidence,
        keyword_only=keyword_only,
        additional_touches=list(additional_touches or []),
        booking_ref=booking_ref,
        booking_status=booking_status,
        revision=1,
        created_at=now(),
        updated_at=now(),
    )
    session.add(row)
    session.flush()
    return row


def update_enquiry(
    session,
    *,
    workspace_id: str,
    enquiry_id: str,
    expected_revision: int,
    changes: dict[str, Any],
) -> CampaignEnquiry:
    from .db import User, lock_row

    row = lock_row(session, CampaignEnquiry, enquiry_id)
    if row is None or row.workspace_id != workspace_id:
        raise Error("NOT_FOUND", "Enquiry not found.", 404)
    if row.revision != expected_revision:
        raise Error("REVISION_CONFLICT", f"Enquiry is at revision {row.revision}, not {expected_revision}.", 409)
    for key in ("owner_user_id", "backup_user_id"):
        if changes.get(key) and not session.scalar(select(User.id).where(
                User.workspace_id == workspace_id, User.id == changes[key])):
            raise Error("NOT_FOUND", "Workspace member not found.", 404)
    if changes.keys() - {"owner_user_id", "backup_user_id", "first_replied_at_utc", "booking_ref", "booking_status"}:
        raise Error("INVALID_CHANGE", "Unrecognized follow-up field.", 422)
    if changes.get("booking_status") not in (None, "booked", "rescheduled", "cancelled"):
        raise Error("INVALID_CHANGE", "Unrecognized booking status.", 422)
    if len(changes.get("booking_ref") or "") > 80:
        raise Error("INVALID_CHANGE", "Booking reference is too long.", 422)
    if "first_replied_at_utc" in changes and not changes["first_replied_at_utc"]:
        raise Error("INVALID_REPLY_TIME", "Provide a valid first reply time.", 422)
    if changes.get("first_replied_at_utc"):
        try:
            stamp = datetime.fromisoformat(changes["first_replied_at_utc"])
        except ValueError as exc:
            raise Error("INVALID_REPLY_TIME", "Invalid reply time.", 422) from exc
        if not stamp.tzinfo or stamp < datetime.fromisoformat(row.received_at_utc):
            raise Error("INVALID_REPLY_TIME", "Supply an offset and a time after receipt.", 422)
        changes["first_replied_at_utc"] = stamp.astimezone(UTC).isoformat()
    for key in ("owner_user_id", "backup_user_id", "first_replied_at_utc", "booking_ref", "booking_status"):
        if key in changes:
            setattr(row, key, changes[key])
    row.revision += 1
    row.updated_at = now()
    session.flush()
    return row


def record_incident(
    session,
    *,
    workspace_id: str,
    campaign_id: str,
    issue_date: str,
    platform: str,
    symptom: str,
    minutes_lost: int = 0,
    fixed: bool = False,
    resolution: str | None = None,
    bank_id: str | None = None,
    environment: str = "offline",
    evidence_ref: str | None = None,
) -> CampaignIncident:
    row = CampaignIncident(
        id=uid(),
        workspace_id=workspace_id,
        campaign_id=campaign_id,
        issue_date=issue_date,
        bank_id=bank_id,
        platform=platform,
        environment=environment,
        symptom=symptom,
        minutes_lost=max(0, int(minutes_lost)),
        fixed=bool(fixed),
        resolution=resolution,
        evidence_ref=evidence_ref,
        created_at=now(),
    )
    session.add(row)
    session.flush()
    return row


def weekly_report(
    session,
    *,
    workspace_id: str,
    campaign_id: str,
    start_ist: str,
    end_ist: str,
    as_of_utc: str | None = None,
) -> dict[str, Any]:
    """Generate the Friday review report in strict business-outcome order."""
    tz = ZoneInfo("Asia/Kolkata")
    def boundary(value):
        try:
            dt = datetime.fromisoformat(value)
        except ValueError:
            raise Error("REPORT_DATE_INVALID", "Provide valid ISO dates.", 422) from None
        return (dt if dt.tzinfo else dt.replace(tzinfo=tz)).astimezone(UTC).isoformat()

    start_utc, end_utc = boundary(start_ist), boundary(end_ist)
    if end_utc <= start_utc:
        raise Error("REPORT_DATE_INVALID", "The report must end after it starts.", 422)
    ts_now = as_of_utc or now()

    releases = list(
        session.scalars(
            select(CampaignCreativeRelease).where(
                CampaignCreativeRelease.workspace_id == workspace_id,
                CampaignCreativeRelease.campaign_id == campaign_id,
                CampaignCreativeRelease.released_at_utc <= min(ts_now, end_utc),
            )
        )
    )
    enquiries = list(
        session.scalars(
            select(CampaignEnquiry).where(
                CampaignEnquiry.workspace_id == workspace_id,
                CampaignEnquiry.campaign_id == campaign_id,
                CampaignEnquiry.received_at_utc >= start_utc,
                CampaignEnquiry.received_at_utc <= end_utc,
            )
        )
    )
    snapshots = list(
        session.scalars(
            select(CampaignMetricSnapshot).where(
                CampaignMetricSnapshot.workspace_id == workspace_id,
                CampaignMetricSnapshot.campaign_id == campaign_id,
                CampaignMetricSnapshot.period_start_utc >= start_utc,
                CampaignMetricSnapshot.period_end_utc <= end_utc,
            )
        )
    )

    by_pillar: dict[int, int] = {}
    by_creative: dict[str, int] = {}
    unknown_enquiries = 0
    unassigned = 0
    overdue = 0
    unique_bookings: set[str] = set()

    for enq in enquiries:
        if enq.owner_user_id is None:
            unassigned += 1
        if enq.first_replied_at_utc is None and enq.reply_due_utc and enq.reply_due_utc < ts_now:
            overdue += 1
        if enq.primary_pillar is None:
            unknown_enquiries += 1
        else:
            by_pillar[enq.primary_pillar] = by_pillar.get(enq.primary_pillar, 0) + 1
        if enq.primary_creative_key:
            by_creative[enq.primary_creative_key] = by_creative.get(enq.primary_creative_key, 0) + 1
        if enq.booking_ref and enq.booking_status in ("booked", "rescheduled", None):
            unique_bookings.add(enq.booking_ref)

    distinct_creatives = len(releases)
    original_count = sum(1 for r in releases if not r.is_cut)
    cut_count = sum(1 for r in releases if r.is_cut)

    # Aggregate snapshots separating account totals from attributable events; missing remains None
    def sum_or_none(items, attr):
        vals = [getattr(i, attr) for i in items if getattr(i, attr) is not None]
        return sum(vals) if vals else None

    attributable_snaps = [s for s in snapshots if not s.account_total]
    account_snaps = [s for s in snapshots if s.account_total]

    # Compare only creatives exposed for the full reporting window.
    eligible = {r.creative_key: r.pillar for r in releases if r.released_at_utc <= start_utc}
    creatives_by_pillar = {p: list(eligible.values()).count(p) for p in set(eligible.values()) if p}
    matched = {p: sum(by_creative.get(k, 0) for k, pillar in eligible.items() if pillar == p)
               for p in creatives_by_pillar}
    pillar_rates = {
        p: round(matched[p] / creatives_by_pillar[p], 4)
        for p in sorted(creatives_by_pillar.keys())
    }

    return {
        "campaign_id": campaign_id,
        "window": {"start_ist": start_ist, "end_ist": end_ist, "start_utc": start_utc, "end_utc": end_utc},
        "responder_prompts": list(RESPONDER_PROMPTS),
        "review_order": [
            "enquiries_by_creative_and_pillar",
            "unique_calls_booked",
            "useful_comments_and_messages",
            "profile_visits_and_website_clicks",
            "views_and_watch_time",
        ],
        "enquiries": {
            "total": len(enquiries),
            "by_pillar": by_pillar,
            "by_creative": by_creative,
            "unknown_source_count": unknown_enquiries,
            "unassigned_count": unassigned,
            "overdue_count": overdue,
        },
        "calls_booked": {
            "unique_count": len(unique_bookings),
            "booking_refs": sorted(unique_bookings),
        },
        "engagement": {
            "useful_comments": sum_or_none(attributable_snaps, "useful_comments"),
            "messages": sum_or_none(attributable_snaps, "messages"),
        },
        "traffic": {
            "attributable_profile_visits": sum_or_none(attributable_snaps, "profile_visits"),
            "attributable_website_clicks": sum_or_none(attributable_snaps, "website_clicks"),
            "account_total_profile_visits": sum_or_none(account_snaps, "profile_visits"),
            "account_total_website_clicks": sum_or_none(account_snaps, "website_clicks"),
        },
        "reach": {
            "views": sum_or_none(attributable_snaps, "views"),
            "watch_time_seconds": sum_or_none(attributable_snaps, "watch_time_seconds"),
            "account_total_views": sum_or_none(account_snaps, "views"),
            "account_total_watch_time_seconds": sum_or_none(account_snaps, "watch_time_seconds"),
        },
        "inventory": {
            "distinct_released_creatives": distinct_creatives,
            "original_bank_creatives": original_count,
            "standalone_cuts": cut_count,
        },
        "decision_panel": {
            "unlocked": distinct_creatives >= 15,
            "threshold": 15,
            "full_window_creatives": creatives_by_pillar,
            "enquiries_per_creative_by_pillar": pillar_rates,
            "unknown_source_count": unknown_enquiries,
            "auto_adjusts_schedule": False,
        },
    }
