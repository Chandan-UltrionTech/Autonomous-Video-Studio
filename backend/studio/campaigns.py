"""Campaign bank, immutable brief revisions, seed validation, and draft-only preparation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import select

from .contracts import CreateVideo, Error, ExecutionFeatures, ProductionProfileSpec, digest
from .db import (
    Campaign,
    CampaignIdea,
    CampaignIdeaRevision,
    JobIdeaLink,
    lock_workspace,
    now,
    uid,
)
from .finance import build_quote_breakdown, micro_to_usd
from .production_profiles import (
    PRODUCTION_PROFILE_VERSION,
    default_targets_for_profile,
    long_execution_enabled,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
_SEED_REL = Path("product") / "campaigns" / "ultrion-tech.v1.json"
DEFAULT_SEED_PATH = next(
    (p for p in (REPO_ROOT / _SEED_REL, Path.cwd() / _SEED_REL, Path("/app") / _SEED_REL) if p.is_file()),
    REPO_ROOT / _SEED_REL,
)


def load_seed(path: Path | None = None) -> dict[str, Any]:
    target = path or DEFAULT_SEED_PATH
    with target.open("r", encoding="utf-8") as fh:
        seed = json.load(fh)
    validate_seed(seed)
    return seed


def validate_seed(seed: dict[str, Any]) -> None:
    if seed.get("schema_version") != "1.0.0":
        raise Error("CAMPAIGN_SEED_INVALID", "Unsupported campaign seed schema version.", 422)
    pillars = {p["number"]: p for p in seed.get("pillars") or []}
    if not pillars:
        raise Error("CAMPAIGN_SEED_INVALID", "Campaign seed must define at least one pillar.", 422)
    ideas = seed.get("ideas") or []
    if not ideas:
        raise Error("CAMPAIGN_SEED_INVALID", "Campaign seed must define at least one idea.", 422)
    seen: set[str] = set()
    for row in ideas:
        bank_id = row.get("bank_id")
        if not bank_id or bank_id in seen:
            raise Error("CAMPAIGN_SEED_INVALID", f"Duplicate or missing bank_id '{bank_id}'.", 422)
        seen.add(bank_id)
        if row.get("pillar") not in pillars:
            raise Error("CAMPAIGN_SEED_INVALID", f"Idea '{bank_id}' references unknown pillar {row.get('pillar')}.", 422)
        if row.get("format") not in ("short", "long"):
            raise Error("CAMPAIGN_SEED_INVALID", f"Idea '{bank_id}' has invalid format '{row.get('format')}'.", 422)
        if row.get("source_mode") not in ("script", "outline", "brief_only"):
            raise Error("CAMPAIGN_SEED_INVALID", f"Idea '{bank_id}' has invalid source_mode.", 422)
    for row in ideas:
        for ref in row.get("related_ids") or []:
            if ref not in seen:
                raise Error(
                    "CAMPAIGN_SEED_INVALID",
                    f"Idea '{row['bank_id']}' references unknown related ID '{ref}'.",
                    422,
                )


def campaign_dict(row: Campaign) -> dict[str, Any]:
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "campaign_key": row.campaign_key,
        "name": row.name,
        "audience": row.audience,
        "language": row.language,
        "region": row.region,
        "timezone": row.timezone,
        "brand_name": row.brand_name,
        "brand_asset_id": row.brand_asset_id,
        "logo_requirement": row.logo_requirement,
        "approver_user_id": row.approver_user_id,
        "reply_owner_user_id": row.reply_owner_user_id,
        "reply_backup_user_id": row.reply_backup_user_id,
        "allowed_account_ids": list(row.allowed_account_ids or []),
        "pillars": list(row.pillars or []),
        "source_hash": row.source_hash,
        "policy_revision": row.policy_revision,
        "settings": dict(row.settings or {}),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def idea_dict(
    idea: CampaignIdea,
    current_rev: CampaignIdeaRevision | None,
    *,
    include_revisions: bool = False,
    revisions: list[CampaignIdeaRevision] | None = None,
) -> dict[str, Any]:
    payload = dict(current_rev.payload) if current_rev else {}
    out: dict[str, Any] = {
        "id": idea.id,
        "workspace_id": idea.workspace_id,
        "campaign_id": idea.campaign_id,
        "bank_id": idea.bank_id,
        "pillar": idea.pillar,
        "format": idea.format,
        "source_page": idea.source_page,
        "source_mode": idea.source_mode,
        "current_revision_id": idea.current_revision_id,
        "current_revision_number": idea.current_revision_number,
        "evidence_status": idea.evidence_status,
        "local_edited": idea.local_edited,
        "title": payload.get("title"),
        "required_footage": bool(payload.get("required_footage")),
        "eligible": idea.evidence_status not in ("awaiting_footage", "skipped"),
        "payload": payload,
        "content_hash": current_rev.content_hash if current_rev else None,
        "created_at": idea.created_at,
        "updated_at": idea.updated_at,
    }
    if include_revisions and revisions is not None:
        out["revisions"] = [
            {
                "id": r.id,
                "revision_number": r.revision_number,
                "origin": r.origin,
                "content_hash": r.content_hash,
                "payload": r.payload,
                "created_by": r.created_by,
                "created_at": r.created_at,
            }
            for r in revisions
        ]
        out["original_revision"] = out["revisions"][0] if out["revisions"] else None
    return out


def create_campaign(
    session,
    workspace_id: str,
    *,
    campaign_key: str,
    name: str,
    audience: str,
    language: str = "en",
    region: str = "IN",
    timezone: str = "Asia/Kolkata",
    brand_name: str,
    logo_requirement: str = "",
    pillars: list[dict[str, Any]] | None = None,
    settings: dict[str, Any] | None = None,
) -> Campaign:
    if "approved_logo" in (settings or {}):
        raise Error("FORBIDDEN", "Use the administrator logo policy.", 403)
    lock_workspace(session, workspace_id)
    existing = session.scalar(
        select(Campaign).where(Campaign.workspace_id == workspace_id, Campaign.campaign_key == campaign_key)
    )
    if existing:
        raise Error("CAMPAIGN_EXISTS", f"Campaign '{campaign_key}' already exists in this workspace.", 409)
    row = Campaign(
        id=uid(),
        workspace_id=workspace_id,
        campaign_key=campaign_key,
        name=name,
        audience=audience,
        language=language,
        region=region,
        timezone=timezone,
        brand_name=brand_name,
        logo_requirement=logo_requirement,
        approver_user_id=None,  # Never auto-assign or hard-code an approver
        reply_owner_user_id=None,
        reply_backup_user_id=None,
        allowed_account_ids=[],
        pillars=pillars or [],
        source_hash=None,
        policy_revision=1,
        settings=settings or {},
        created_at=now(),
        updated_at=now(),
    )
    session.add(row)
    session.flush()
    return row


def _canonical_idea_payload(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "bank_id": row["bank_id"],
        "pillar": row["pillar"],
        "format": row["format"],
        "source_page": row["source_page"],
        "source_mode": row["source_mode"],
        "title": row["title"],
        "opening_line": row.get("opening_line"),
        "main_point": row.get("main_point"),
        "on_screen": row.get("on_screen"),
        "required_footage": bool(row.get("required_footage")),
        "explicit_cta": row.get("explicit_cta"),
        "cta_kind": row.get("cta_kind"),
        "supplied_voiceover": row.get("supplied_voiceover"),
        "supplied_on_screen": row.get("supplied_on_screen"),
        "social_copy": row.get("social_copy"),
        "youtube_description": row.get("youtube_description"),
        "beats": row.get("beats") or [],
        "related_ids": row.get("related_ids") or [],
    }


def preview_import(session, workspace_id: str, campaign: Campaign, seed: dict[str, Any]) -> dict[str, Any]:
    validate_seed(seed)
    existing_ideas = {
        row.bank_id: row
        for row in session.scalars(
            select(CampaignIdea).where(
                CampaignIdea.workspace_id == workspace_id,
                CampaignIdea.campaign_id == campaign.id,
            )
        )
    }
    added: list[str] = []
    identical: list[str] = []
    changed_source: list[str] = []
    conflicts: list[str] = []
    for raw in seed["ideas"]:
        payload = _canonical_idea_payload(raw)
        h = digest(payload)
        idea = existing_ideas.get(raw["bank_id"])
        if idea is None:
            added.append(raw["bank_id"])
            continue
        cur = session.get(CampaignIdeaRevision, idea.current_revision_id) if idea.current_revision_id else None
        if cur and cur.content_hash == h:
            identical.append(raw["bank_id"])
        elif idea.local_edited:
            conflicts.append(raw["bank_id"])
        else:
            changed_source.append(raw["bank_id"])
    seed_hash = digest(seed)
    preview_digest = digest(
        {
            "campaign_id": campaign.id,
            "seed_hash": seed_hash,
            "added": sorted(added),
            "identical": sorted(identical),
            "changed_source": sorted(changed_source),
            "conflicts": sorted(conflicts),
        }
    )
    return {
        "campaign_id": campaign.id,
        "seed_hash": seed_hash,
        "preview_digest": preview_digest,
        "total_rows": len(seed["ideas"]),
        "added": added,
        "identical": identical,
        "changed_source": changed_source,
        "conflicts_with_local_edit": conflicts,
    }


def apply_import(
    session,
    workspace_id: str,
    campaign: Campaign,
    actor_id: str | None,
    seed: dict[str, Any],
    preview_digest: str,
) -> dict[str, Any]:
    lock_workspace(session, workspace_id)
    preview = preview_import(session, workspace_id, campaign, seed)
    if preview["preview_digest"] != preview_digest:
        raise Error(
            "IMPORT_PREVIEW_MISMATCH",
            "The import preview digest no longer matches the campaign bank. Re-run preview before applying.",
            409,
        )
    existing_ideas = {
        row.bank_id: row
        for row in session.scalars(
            select(CampaignIdea).where(
                CampaignIdea.workspace_id == workspace_id,
                CampaignIdea.campaign_id == campaign.id,
            )
        )
    }
    created_revisions: list[str] = []
    skipped_conflicts: list[str] = []
    timestamp = now()
    for raw in seed["ideas"]:
        payload = _canonical_idea_payload(raw)
        h = digest(payload)
        idea = existing_ideas.get(raw["bank_id"])
        if idea is None:
            ev_status = "awaiting_footage" if payload["required_footage"] else "not_required"
            idea = CampaignIdea(
                id=uid(),
                workspace_id=workspace_id,
                campaign_id=campaign.id,
                bank_id=raw["bank_id"],
                pillar=raw["pillar"],
                format=raw["format"],
                source_page=raw["source_page"],
                source_mode=raw["source_mode"],
                current_revision_number=1,
                evidence_status=ev_status,
                local_edited=False,
                created_at=timestamp,
                updated_at=timestamp,
            )
            session.add(idea)
            session.flush()
            rev = CampaignIdeaRevision(
                id=uid(),
                workspace_id=workspace_id,
                campaign_id=campaign.id,
                idea_id=idea.id,
                revision_number=1,
                origin="seed_import",
                payload=payload,
                content_hash=h,
                created_by=actor_id,
                created_at=timestamp,
            )
            session.add(rev)
            session.flush()
            idea.current_revision_id = rev.id
            created_revisions.append(raw["bank_id"])
        else:
            cur = session.get(CampaignIdeaRevision, idea.current_revision_id) if idea.current_revision_id else None
            if cur and cur.content_hash == h:
                continue
            if idea.local_edited:
                # Preserve local edit; report conflict without overwriting
                skipped_conflicts.append(raw["bank_id"])
                continue
            next_seq = idea.current_revision_number + 1
            rev = CampaignIdeaRevision(
                id=uid(),
                workspace_id=workspace_id,
                campaign_id=campaign.id,
                idea_id=idea.id,
                revision_number=next_seq,
                origin="seed_import",
                payload=payload,
                content_hash=h,
                created_by=actor_id,
                created_at=timestamp,
            )
            session.add(rev)
            session.flush()
            idea.current_revision_id = rev.id
            idea.current_revision_number = next_seq
            idea.pillar = raw["pillar"]
            idea.format = raw["format"]
            idea.source_page = raw["source_page"]
            idea.source_mode = raw["source_mode"]
            idea.updated_at = timestamp
            created_revisions.append(raw["bank_id"])

    if not campaign.pillars and seed.get("pillars"):
        campaign.pillars = seed["pillars"]
    campaign.source_hash = preview["seed_hash"]
    campaign.updated_at = timestamp
    session.flush()
    return preview | {
        "applied": True,
        "created_or_updated": created_revisions,
        "skipped_conflicts": skipped_conflicts,
    }


def list_ideas(
    session,
    workspace_id: str,
    campaign_id: str,
    *,
    pillar: int | None = None,
    fmt: str | None = None,
    eligible: bool | None = None,
    evidence_status: str | None = None,
    source_mode: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(CampaignIdea).where(
        CampaignIdea.workspace_id == workspace_id,
        CampaignIdea.campaign_id == campaign_id,
    )
    if pillar is not None:
        stmt = stmt.where(CampaignIdea.pillar == pillar)
    if fmt is not None:
        stmt = stmt.where(CampaignIdea.format == fmt)
    if evidence_status is not None:
        stmt = stmt.where(CampaignIdea.evidence_status == evidence_status)
    if source_mode is not None:
        stmt = stmt.where(CampaignIdea.source_mode == source_mode)
    ideas = list(session.scalars(stmt.order_by(CampaignIdea.pillar, CampaignIdea.bank_id)))
    out = []
    for idea in ideas:
        cur = session.get(CampaignIdeaRevision, idea.current_revision_id) if idea.current_revision_id else None
        d = idea_dict(idea, cur)
        if eligible is not None and d["eligible"] != eligible:
            continue
        out.append(d)
    return out


def revise_idea(
    session,
    workspace_id: str,
    idea: CampaignIdea,
    actor_id: str,
    *,
    expected_revision: int,
    changes: dict[str, Any],
) -> dict[str, Any]:
    lock_workspace(session, workspace_id)
    session.refresh(idea)
    if idea.current_revision_number != expected_revision:
        raise Error(
            "REVISION_CONFLICT",
            f"Idea '{idea.bank_id}' is at revision {idea.current_revision_number}, not {expected_revision}.",
            409,
        )
    cur = session.get(CampaignIdeaRevision, idea.current_revision_id) if idea.current_revision_id else None
    merged = dict(cur.payload if cur else {})
    allowed_fields = {
        "title",
        "opening_line",
        "main_point",
        "on_screen",
        "explicit_cta",
        "cta_kind",
        "supplied_voiceover",
        "supplied_on_screen",
        "social_copy",
        "youtube_description",
        "beats",
        "related_ids",
    }
    for key, value in changes.items():
        if key in allowed_fields:
            merged[key] = value
    next_seq = idea.current_revision_number + 1
    rev = CampaignIdeaRevision(
        id=uid(),
        workspace_id=workspace_id,
        campaign_id=idea.campaign_id,
        idea_id=idea.id,
        revision_number=next_seq,
        origin="local_edit",
        payload=merged,
        content_hash=digest(merged),
        created_by=actor_id,
        created_at=now(),
    )
    session.add(rev)
    session.flush()
    idea.current_revision_id = rev.id
    idea.current_revision_number = next_seq
    idea.local_edited = True
    idea.updated_at = now()
    session.flush()
    revs = list(
        session.scalars(
            select(CampaignIdeaRevision)
            .where(CampaignIdeaRevision.idea_id == idea.id)
            .order_by(CampaignIdeaRevision.revision_number)
        )
    )
    return idea_dict(idea, rev, include_revisions=True, revisions=revs)


def resolve_cta(campaign: Campaign, idea_payload: dict[str, Any]) -> dict[str, Any]:
    """CTA precedence: evidence accuracy -> explicit copy -> pillar default."""
    if idea_payload.get("required_footage"):
        note = "Evidence accuracy takes precedence: script/CTA must match the cleared recording."
    else:
        note = None
    explicit = idea_payload.get("explicit_cta")
    if explicit:
        return {"text": explicit, "source": "explicit_copy", "kind": idea_payload.get("cta_kind"), "evidence_note": note}
    pillar_num = idea_payload.get("pillar")
    for p in campaign.pillars or []:
        if p.get("number") == pillar_num:
            return {
                "text": p.get("default_short_cta") or "",
                "source": "pillar_default",
                "kind": None,
                "evidence_note": note,
            }
    return {"text": "", "source": "none", "kind": None, "evidence_note": note}


def prepare_idea(
    session,
    workspace_id: str,
    actor_id: str,
    campaign: Campaign,
    idea: CampaignIdea,
    *,
    duration_seconds: int | None = None,
    cleared_asset_hashes: list[str] | None = None,
    max_cost: float = 2.0,
) -> dict[str, Any]:
    """Prepare an immutable draft brief and quote inputs without calling any model or queuing a job."""
    cur = session.get(CampaignIdeaRevision, idea.current_revision_id) if idea.current_revision_id else None
    payload = dict(cur.payload) if cur else {}
    fmt = idea.format
    aspect = "16:9" if fmt == "long" else "9:16"
    if duration_seconds is None:
        if fmt == "long":
            beats = payload.get("beats") or []
            beat_end = max((int(b.get("end_seconds", 0)) for b in beats), default=0)
            duration = beat_end if 300 <= beat_end <= 420 else 360
        else:
            duration = 45
    else:
        duration = int(duration_seconds)

    missing_requirements: list[str] = []
    status = "ready_for_draft"
    if (idea.pillar == 3 or payload.get("required_footage")) and idea.evidence_status not in {"cleared", "skipped"}:
        missing_requirements.append("Real screen recording with fictional data cleared by a product owner is required before generation.")
        status = "blocked_awaiting_footage"
    elif idea.evidence_status == "skipped":
        missing_requirements.append("Idea is marked skipped because the required feature is unavailable.")
        status = "blocked_skipped"

    elif idea.bank_id == "S25" and cleared_asset_hashes and idea.evidence_status == "cleared":
        # Only the verified prepare route can supply an eligible recording set.
        pass
    elif idea.pillar == 3 or payload.get("required_footage"):
        status = "blocked_pending_comparison"
        missing_requirements.append("Review the verified source-to-final footage mapping before generation.")

    if fmt == "long" and not long_execution_enabled():
        missing_requirements.append("Long-form execution is currently gated (draft preparation and quoting remain available).")

    cta = resolve_cta(campaign, payload)
    targets = default_targets_for_profile(fmt, export_only=True)
    brief_parts = []
    if payload.get("supplied_voiceover"):
        brief_parts.append(f"Supplied voice-over:\n{payload['supplied_voiceover']}")
    else:
        if payload.get("opening_line"):
            brief_parts.append(f"Opening: {payload['opening_line']}")
        if payload.get("main_point"):
            brief_parts.append(f"Main point: {payload['main_point']}")
        if payload.get("on_screen"):
            brief_parts.append(f"On screen: {payload['on_screen']}")
    if payload.get("beats"):
        beat_lines = [f"{b['start_seconds']}–{b['end_seconds']}s {b['label']}: {b['summary']}" for b in payload["beats"]]
        brief_parts.append("Timed outline:\n" + "\n".join(beat_lines))
    if cta["text"]:
        brief_parts.append(f"Closing action ({cta['source']}): {cta['text']}")
    if campaign.logo_requirement:
        brief_parts.append(f"Brand rule: {campaign.brand_name}. {campaign.logo_requirement}")

    cv = CreateVideo(
        topic=payload.get("title") or idea.bank_id,
        brief="\n\n".join(brief_parts)[:5000],
        audience=campaign.audience[:240],
        language=campaign.language,
        region=campaign.region,
        aspect_ratio=aspect,
        target_duration_seconds=duration,
        production_profile=ProductionProfileSpec(
            version=PRODUCTION_PROFILE_VERSION,
            kind=fmt,
            editorial_revision=cur.id if cur else None,
            cleared_asset_hashes=cleared_asset_hashes or [],
        ),
        targets=targets,
        execution=ExecutionFeatures(workflow_engine="langgraph_v1", graph_version="3.0.0",
                                    multi_agent_stage1=True, scene_parallel=False)
        if idea.bank_id == "S25" and status == "ready_for_draft" else None,
        generation={"max_cost": max_cost},
    )
    quote = build_quote_breakdown(session, workspace_id=workspace_id, request=cv)
    return {
        "status": status,
        "draft_only": True,
        "grants_release_authority": False,
        "campaign_id": campaign.id,
        "idea_id": idea.id,
        "bank_id": idea.bank_id,
        "idea_revision_id": cur.id if cur else None,
        "revision_number": idea.current_revision_number,
        "source_mode": idea.source_mode,
        "format": fmt,
        "aspect_ratio": aspect,
        "duration_seconds": duration,
        "audience": campaign.audience,
        "language": campaign.language,
        "region": campaign.region,
        "timezone": campaign.timezone,
        "brand_name": campaign.brand_name,
        "logo_requirement": campaign.logo_requirement,
        "reply_owner_user_id": campaign.reply_owner_user_id,
        "cta": cta,
        "effective_brief": cv.brief,
        "supplied_voiceover": payload.get("supplied_voiceover"),
        "social_copy": payload.get("social_copy"),
        "youtube_description": payload.get("youtube_description"),
        "candidate_targets": targets,
        "linked_assets": list(cleared_asset_hashes or []),
        "missing_requirements": missing_requirements,
        "quote_inputs": cv.model_dump(mode="json"),
        "estimate": {
            "low_usd": quote["low_usd"],
            "expected_usd": quote["expected_usd"],
            "conservative_usd": quote["conservative_usd"],
            "expected_micro_usd": quote["expected_micro_usd"],
            "estimated_wall_seconds": round(duration * 4.0),
            "confidence": quote["confidence"],
            "unknown_components": quote["unknown_components"],
        },
    }


def prepare_batch_drafts(
    session,
    workspace_id: str,
    actor_id: str,
    campaign: Campaign,
    idea_ids: list[str],
) -> dict[str, Any]:
    if not idea_ids or len(idea_ids) > 5:
        raise Error("BATCH_SIZE_INVALID", "Select between 1 and 5 ideas for draft preparation.", 422)
    if len(set(idea_ids)) != len(idea_ids):
        raise Error("BATCH_DUPLICATE_ID", "Each idea in a draft batch must be unique.", 422)
    items = []
    total_exp_micro = 0
    total_high_micro = 0
    total_wall_seconds = 0
    for idea_id in idea_ids:
        idea = session.get(CampaignIdea, idea_id)
        if idea is None or idea.workspace_id != workspace_id or idea.campaign_id != campaign.id:
            raise Error("NOT_FOUND", "Campaign idea not found.", 404)
        prep = prepare_idea(session, workspace_id, actor_id, campaign, idea)
        items.append(prep)
        total_exp_micro += int(prep["estimate"]["expected_micro_usd"])
        total_high_micro += int(round(float(prep["estimate"]["conservative_usd"]) * 1_000_000))
        total_wall_seconds += int(prep["estimate"]["estimated_wall_seconds"])
    return {
        "campaign_id": campaign.id,
        "draft_only": True,
        "grants_generation_authority": False,
        "grants_release_authority": False,
        "count": len(items),
        "total_expected_usd": micro_to_usd(total_exp_micro),
        "total_conservative_usd": micro_to_usd(total_high_micro),
        "total_estimated_wall_seconds": total_wall_seconds,
        "items": items,
    }


def pin_job_to_idea_revision(session, workspace_id: str, job_id: str, idea_revision_id: str, *, conf=None) -> JobIdeaLink:
    rev = session.get(CampaignIdeaRevision, idea_revision_id)
    if rev is None or rev.workspace_id != workspace_id:
        raise Error("NOT_FOUND", "Idea revision not found.", 404)
    idea = session.scalar(select(CampaignIdea).where(CampaignIdea.id == rev.idea_id).with_for_update())
    if not idea or idea.workspace_id != workspace_id or idea.current_revision_id != rev.id:
        raise Error("STALE_IDEA", "Prepare the current campaign revision before generation.", 409)
    campaign = session.get(Campaign, rev.campaign_id)
    if campaign and campaign.workspace_id == workspace_id and (campaign.settings or {}).get("approved_logo"):
        from .db import Job

        job = session.get(Job, job_id)
        if not job or job.workspace_id != workspace_id:
            raise Error("NOT_FOUND", "Unknown campaign job.", 404)
        job.applied = job.applied | {"campaign_logo": campaign.settings["approved_logo"]}
    if idea.bank_id == "S25" and conf is not None:
        from .db import Job
        from .demo_evidence import recording_plan, resolve_recordings

        job = session.get(Job, job_id)
        records = resolve_recordings(session, conf, workspace_id, idea)
        execution = (job.config.get("execution") or {}) if job else {}
        profile = (job.config.get("production_profile") or {}) if job else {}
        if (not job or job.workspace_id != workspace_id or execution.get("graph_version") != "3.0.0"
                or execution.get("workflow_engine") != "langgraph_v1" or execution.get("scene_parallel")
                or profile.get("kind") != "short" or profile.get("editorial_revision") != rev.id
                or sorted({span.source_sha256 for span, _ in records}) != profile.get("cleared_asset_hashes")):
            raise Error("EVIDENCE_REQUIRED", "Prepare a current Graph 3 recording-backed short.", 409)
        job.applied = job.applied | {"recording_plan": recording_plan(records)}
    elif idea.evidence_status == "skipped" or idea.pillar == 3 or rev.payload.get("required_footage"):
        raise Error("EVIDENCE_REQUIRED", "Generation requires a cleared recording and verified compositor mapping.", 409)
    link = JobIdeaLink(
        id=uid(),
        workspace_id=workspace_id,
        job_id=job_id,
        campaign_id=rev.campaign_id,
        idea_id=rev.idea_id,
        idea_revision_id=rev.id,
        created_at=now(),
    )
    session.add(link)
    session.flush()
    return link
