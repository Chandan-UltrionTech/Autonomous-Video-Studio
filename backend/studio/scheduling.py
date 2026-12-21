"""Workspace-level Global Schedule Release Time separated for Shorts (9:16) vs Long-Form (16:9)."""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select

from .contracts import Error, GlobalScheduleInput, utcnow
from .db import Account, GlobalSchedule, Publication, now
from .workflow import audit

FORMAT_CLASSES = ("shorts", "long_form")

DEFAULT_SCHEDULES: dict[str, dict] = {
    "shorts": {
        "format_class": "shorts",
        "enabled": True,
        "timezone": "UTC",
        "release_windows": ["10:00", "15:00", "20:00"],
        "active_days": [0, 1, 2, 3, 4, 5, 6],
        "daily_cap": 3,
        "min_spacing_minutes": 180,
    },
    "long_form": {
        "format_class": "long_form",
        "enabled": True,
        "timezone": "UTC",
        "release_windows": ["18:00"],
        "active_days": [0, 1, 2, 3, 4, 5, 6],
        "daily_cap": 1,
        "min_spacing_minutes": 720,
    },
}

_OCCUPIED_STATUSES = {"queued", "scheduled", "dispatching", "uploading", "processing", "published"}


def resolve_format_class(
    *,
    aspect_ratio: str | None = None,
    surface: str | None = None,
    width: int | None = None,
    height: int | None = None,
    duration_seconds: float | None = None,
    explicit: str | None = None,
) -> str:
    """Classify a video/deliverable into 'shorts' or 'long_form'."""
    if explicit in FORMAT_CLASSES:
        return explicit
    if surface in {"shorts", "reels"}:
        return "shorts"
    if surface in {"standard", "video"}:
        return "long_form"
    if aspect_ratio == "16:9":
        return "long_form"
    if aspect_ratio == "9:16":
        return "shorts"
    if width and height:
        return "long_form" if width > height else "shorts"
    if duration_seconds is not None and duration_seconds > 90:
        return "long_form"
    return "shorts"


def _schedule_dict(row: GlobalSchedule) -> dict:
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "format_class": row.format_class,
        "enabled": bool(row.enabled),
        "timezone": row.timezone,
        "release_windows": list(row.release_windows or []),
        "active_days": list(row.active_days if row.active_days is not None else [0, 1, 2, 3, 4, 5, 6]),
        "daily_cap": int(row.daily_cap),
        "min_spacing_minutes": int(row.min_spacing_minutes),
        "updated_at": row.updated_at,
    }


def get_global_schedules(session, workspace_id: str) -> dict[str, dict]:
    """Return both 'shorts' and 'long_form' global schedules for a workspace."""
    rows = {
        row.format_class: row
        for row in session.scalars(
            select(GlobalSchedule).where(GlobalSchedule.workspace_id == workspace_id)
        )
    }
    output: dict[str, dict] = {}
    for fmt in FORMAT_CLASSES:
        if fmt in rows:
            output[fmt] = _schedule_dict(rows[fmt])
        else:
            output[fmt] = {"id": None, "workspace_id": workspace_id, "updated_at": None, **DEFAULT_SCHEDULES[fmt]}
    return output


def upsert_global_schedule(
    session,
    workspace_id: str,
    actor_id: str,
    format_class: str,
    body: GlobalScheduleInput,
) -> dict:
    if format_class not in FORMAT_CLASSES:
        raise Error("INVALID_FORMAT_CLASS", "Schedule format_class must be 'shorts' or 'long_form'.", 422)
    row = session.scalar(
        select(GlobalSchedule).where(
            GlobalSchedule.workspace_id == workspace_id,
            GlobalSchedule.format_class == format_class,
        )
    )
    if row is None:
        row = GlobalSchedule(workspace_id=workspace_id, format_class=format_class)
        session.add(row)
    row.enabled = body.enabled
    row.timezone = body.timezone
    row.release_windows = list(body.release_windows)
    row.active_days = list(body.active_days)
    row.daily_cap = body.daily_cap
    row.min_spacing_minutes = body.min_spacing_minutes
    row.updated_at = now()
    session.flush()
    audit(
        session,
        workspace_id,
        actor_id,
        "global_schedule.updated",
        row.id,
        format_class=format_class,
        timezone=row.timezone,
        daily_cap=row.daily_cap,
    )
    return _schedule_dict(row)


def _parse_hhmm(value: str) -> time:
    hh, mm = value.split(":", 1)
    return time(hour=int(hh), minute=int(mm))


def _occupied_times_for_account(session, workspace_id: str, account_id: str) -> list[datetime]:
    rows = session.scalars(
        select(Publication).where(
            Publication.workspace_id == workspace_id,
            Publication.account_id == account_id,
            Publication.status.in_(_OCCUPIED_STATUSES),
        )
    )
    times: list[datetime] = []
    for pub in rows:
        raw = pub.scheduled_at or pub.next_at or pub.created_at
        if not raw:
            continue
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            continue
        times.append(dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc))
    return times


def next_open_slot(
    session,
    workspace_id: str,
    account_id: str,
    format_class: str,
    *,
    after: datetime | None = None,
    lookahead_days: int = 30,
) -> str | None:
    """Compute the next open DST-safe UTC ISO release slot for an account and format_class.

    Honors:
    - enabled flag & active_days
    - release_windows in schedule.timezone (using ZoneInfo for DST transitions)
    - daily_cap (capped by account.daily_publish_cap if lower)
    - min_spacing_minutes against existing occupied Publication timestamps for this account
    """
    if format_class not in FORMAT_CLASSES:
        raise Error("INVALID_FORMAT_CLASS", "Schedule format_class must be 'shorts' or 'long_form'.", 422)
    schedules = get_global_schedules(session, workspace_id)
    sched = schedules[format_class]
    if not sched["enabled"] or not sched["release_windows"]:
        return None

    account = session.get(Account, account_id)
    if account is None or account.workspace_id != workspace_id:
        raise Error("NOT_FOUND", "Destination account not found in this workspace.", 404)

    effective_cap = sched["daily_cap"]
    if account.daily_publish_cap is not None:
        effective_cap = min(effective_cap, int(account.daily_publish_cap))
    min_spacing = timedelta(minutes=int(sched["min_spacing_minutes"]))

    tz = ZoneInfo(sched["timezone"])
    base_utc = (after or utcnow()).astimezone(timezone.utc)
    base_local = base_utc.astimezone(tz)
    occupied_utc = _occupied_times_for_account(session, workspace_id, account_id)
    occupied_by_day: dict[str, int] = {}
    for dt in occupied_utc:
        day_key = dt.astimezone(tz).date().isoformat()
        occupied_by_day[day_key] = occupied_by_day.get(day_key, 0) + 1

    active_days = set(sched["active_days"])
    windows = sorted(_parse_hhmm(w) for w in sched["release_windows"])

    for offset in range(lookahead_days):
        local_date = base_local.date() + timedelta(days=offset)
        if local_date.weekday() not in active_days:
            continue
        day_key = local_date.isoformat()
        if occupied_by_day.get(day_key, 0) >= effective_cap:
            continue
        for slot_time in windows:
            # Construct local datetime with ZoneInfo; fold=0 picks the first occurrence during fall-back DST.
            local_dt = datetime(
                local_date.year,
                local_date.month,
                local_date.day,
                slot_time.hour,
                slot_time.minute,
                tzinfo=tz,
                fold=0,
            )
            # Detect spring-forward nonexistent time by round-tripping through UTC.
            candidate_utc = local_dt.astimezone(timezone.utc)
            if candidate_utc <= base_utc:
                continue
            if any(abs(candidate_utc - existing) < min_spacing for existing in occupied_utc):
                continue
            return candidate_utc.isoformat()
    return None
