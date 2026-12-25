"""FastAPI routes for the opt-in campaign bank and immutable brief revisions."""

from typing import Any, Literal

from fastapi import Header, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from .campaign_outcomes import (
    record_enquiry,
    record_incident,
    update_enquiry,
    weekly_report,
)
from .campaigns import (
    apply_import,
    campaign_dict,
    create_campaign,
    idea_dict,
    list_ideas,
    load_seed,
    prepare_batch_drafts,
    prepare_idea,
    preview_import,
    revise_idea,
)
from .contracts import Error
from .cuts import create_cut_source, cut_dict
from .db import Campaign, CampaignIdea, CampaignIdeaRevision, CutSource, EvidenceSpan, db, now
from .demo_evidence import REQUIRED_S25_EVENTS, evidence_dict, record_evidence_span, verify_evidence_for_idea
from .release_reservations import (
    cancel_release_reservation,
    edit_release_reservation,
    reservation_dict,
    reserve_release_slot,
    update_campaign_policy,
)
from .workflow import audit, scoped


class CreateCampaignBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    campaign_key: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9-]+$")
    name: str = Field(min_length=1, max_length=180)
    audience: str = Field(min_length=1, max_length=1000)
    language: str = Field(default="en", max_length=30)
    region: str = Field(default="IN", pattern=r"^[A-Z]{2}$")
    timezone: str = Field(default="Asia/Kolkata", max_length=100)
    brand_name: str = Field(min_length=1, max_length=120)
    logo_requirement: str = Field(default="", max_length=500)
    pillars: list[dict[str, Any]] = Field(default_factory=list)
    settings: dict[str, Any] = Field(default_factory=dict)


class ImportIdeasBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["preview", "apply"] = "preview"
    preview_digest: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    seed: dict[str, Any] | None = None


class ReviseIdeaBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    changes: dict[str, Any]


class EvidenceStatusBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["awaiting_footage", "cleared", "skipped", "not_required"]
    reason: str = Field(default="", max_length=500)


class PrepareIdeaBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    duration_seconds: int | None = Field(default=None, ge=3, le=420)
    cleared_asset_hashes: list[str] = Field(default_factory=list, max_length=16)
    max_cost: float = Field(default=2.0, gt=0, le=100.0)


class PrepareBatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idea_ids: list[str] = Field(min_length=1, max_length=5)


class RecordEvidenceSpanBody(BaseModel):
    source_artifact_id: str = Field(min_length=1, max_length=36)
    model_config = ConfigDict(extra="forbid")

    source_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    source_duration_ms: int = Field(gt=0)
    in_ms: int = Field(ge=0)
    out_ms: int = Field(gt=0)
    feature_name: str = Field(min_length=1, max_length=120)
    claim: str = Field(min_length=1, max_length=1000)
    event_tags: list[str] = Field(default_factory=list, max_length=16)
    dataset_kind: Literal["fictional", "client_exception"] = "fictional"
    permission_ref: str | None = Field(default=None, max_length=180)
    clearance_status: Literal["pending", "cleared", "rejected"] = "pending"
    expires_at: str | None = None
    transforms: dict[str, Any] = Field(default_factory=dict)


class CreateCutBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    child_version_id: str = Field(min_length=1, max_length=36)
    parent_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    source_ranges: list[dict[str, int]] = Field(min_length=1, max_length=10)
    crop_spec: dict[str, Any] = Field(default_factory=dict)
    caption_decisions: dict[str, Any] = Field(default_factory=dict)
    narration_decisions: dict[str, Any] = Field(default_factory=dict)
    cta_text: str | None = Field(default=None, max_length=500)


class BusinessCalendar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workdays: list[int] = Field(min_length=1, max_length=7)
    start_hour: int = Field(ge=0, le=22)
    end_hour: int = Field(ge=1, le=23)
    holidays: list[str] = Field(default_factory=list, max_length=365)


class ProfileReadiness(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bio: bool
    website: bool
    contact_path: bool
    free_call: bool
    pinned_post: bool


class CampaignPolicyBody(BaseModel):
    logo_png: str | None = Field(default=None, max_length=131072)
    profile_readiness: ProfileReadiness | None = None
    business_calendar: BusinessCalendar | None = None
    model_config = ConfigDict(extra="forbid")

    approver_user_id: str | None = None
    allowed_account_ids: list[str] | None = None
    reply_owner_user_id: str | None = None
    reply_backup_user_id: str | None = None


class ReserveReleaseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    campaign_id: str | None = None
    account_id: str = Field(min_length=1, max_length=36)
    scheduled_at: str = Field(min_length=10, max_length=40)
    display_timezone: str = Field(default="Asia/Kolkata", max_length=100)
    daily_cap: int = Field(default=1, ge=1, le=50)


class EditReservationBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    scheduled_at: str | None = None


class CancelReservationBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)


class RecordEnquiryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contact_ref: str = Field(min_length=1, max_length=120)
    received_at_iso: str = Field(min_length=10, max_length=40)
    owner_user_id: str | None = None
    backup_user_id: str | None = None
    primary_creative_key: str | None = None
    primary_pillar: int | None = Field(default=None, ge=1)
    keyword_only: bool = False
    attribution_confidence: Literal["direct", "assisted", "unknown"] = "unknown"
    additional_touches: list[str] = Field(default_factory=list, max_length=10)
    booking_ref: str | None = None
    booking_status: Literal["booked", "rescheduled", "cancelled"] | None = None


class UpdateEnquiryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    changes: dict[str, str | None]


class RecordIncidentBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    platform: str = Field(min_length=1, max_length=40)
    symptom: str = Field(min_length=1, max_length=1000)
    minutes_lost: int = Field(default=0, ge=0)
    fixed: bool = False
    resolution: str | None = None
    bank_id: str | None = None
    environment: Literal["offline", "pilot"] = "offline"
    evidence_ref: str | None = None


def _history_page(session, model, workspace_id, campaign_id, cursor, fields):
    """Continue within this campaign, with a deterministic order for equal timestamps."""
    if cursor == "-":
        return [], "-"
    scope = (model.workspace_id == workspace_id, model.campaign_id == campaign_id)
    query = select(model).where(*scope)
    if cursor:
        anchor = session.scalar(query.where(model.id == cursor))
        if anchor is None:
            raise Error("INVALID_CURSOR", "Reload campaign history to continue.", 422)
        query = query.where(
            (model.created_at < anchor.created_at)
            | ((model.created_at == anchor.created_at) & (model.id < anchor.id))
        )
    page = session.scalars(query.order_by(model.created_at.desc(), model.id.desc()).limit(201)).all()
    return ([{name: getattr(row, name) for name in fields.split()} for row in page[:200]],
            page[199].id if len(page) > 200 else "-")


def _command(session, actor, request, body, key):
    from .contracts import digest
    from .db import CampaignCommand, lock_workspace

    lock_workspace(session, actor.workspace_id)
    scoped_key = digest([actor.workspace_id, actor.id, request.method, request.url.path, key])
    fingerprint = digest(body.model_dump(mode="json"))
    previous = session.get(CampaignCommand, scoped_key)
    if previous:
        if previous.request_hash != fingerprint:
            raise Error("IDEMPOTENCY_CONFLICT", "This key belongs to another campaign request.", 409)
        return previous
    return CampaignCommand(key_hash=scoped_key, workspace_id=actor.workspace_id, request_hash=fingerprint)


def _complete(session, command, request, result):
    from .api import data

    command.result = result
    session.add(command)
    return data(request, result)


def register_campaigns(app, conf, Actor):
    from .api import BASE, claims, data, key_required

    @app.get(f"{BASE}/campaigns")
    def get_campaigns(request: Request, actor: Actor):
        with db(conf) as session:
            rows = list(
                session.scalars(
                    select(Campaign)
                    .where(Campaign.workspace_id == actor.workspace_id)
                    .order_by(Campaign.created_at.desc())
                )
            )
            return data(request, [campaign_dict(r) for r in rows])

    @app.post(f"{BASE}/campaigns", status_code=201)
    def post_campaign(
        request: Request,
        actor: Actor,
        body: CreateCampaignBody,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "produce")
        key_required(idempotency_key)
        with db(conf, write=True) as session:
            command = _command(session, actor, request, body, idempotency_key)
            if command.result is not None:
                return data(request, command.result)
            row = create_campaign(session, actor.workspace_id, **body.model_dump())
            audit(session, actor.workspace_id, actor.id, "campaign.created", row.id, key=row.campaign_key)
            return _complete(session, command, request, campaign_dict(row))

    @app.get(f"{BASE}/campaigns/{{campaign_id}}")
    def get_campaign(request: Request, campaign_id: str, actor: Actor):
        with db(conf) as session:
            row = scoped(session, Campaign, campaign_id, actor.workspace_id)
            return data(request, campaign_dict(row))

    @app.post(f"{BASE}/campaigns/{{campaign_id}}/ideas/import")
    def post_import_ideas(
        request: Request,
        campaign_id: str,
        actor: Actor,
        body: ImportIdeasBody,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "produce")
        if body.mode == "apply":
            key_required(idempotency_key)
            if not body.preview_digest:
                raise Error("IMPORT_PREVIEW_REQUIRED", "Supply preview_digest from a preview call before applying.", 422)
        seed = body.seed if body.seed is not None else load_seed()
        with db(conf, write=body.mode == "apply") as session:
            campaign = scoped(session, Campaign, campaign_id, actor.workspace_id)
            if body.mode == "preview":
                return data(request, preview_import(session, actor.workspace_id, campaign, seed))
            command = _command(session, actor, request, body, idempotency_key)
            if command.result is not None:
                return data(request, command.result)
            result = apply_import(session, actor.workspace_id, campaign, actor.id, seed, body.preview_digest)
            audit(
                session,
                actor.workspace_id,
                actor.id,
                "campaign.ideas_imported",
                campaign.id,
                added=len(result["added"]),
                changed=len(result["changed_source"]),
                conflicts=len(result["skipped_conflicts"]),
            )
            return _complete(session, command, request, result)

    @app.get(f"{BASE}/campaigns/{{campaign_id}}/ideas")
    def get_campaign_ideas(
        request: Request,
        campaign_id: str,
        actor: Actor,
        pillar: int | None = Query(default=None, ge=1),
        fmt: str | None = Query(default=None, alias="format", pattern=r"^(short|long)$"),
        eligible: bool | None = Query(default=None),
        evidence_status: str | None = Query(default=None),
        source_mode: str | None = Query(default=None, pattern=r"^(script|outline|brief_only)$"),
    ):
        with db(conf) as session:
            scoped(session, Campaign, campaign_id, actor.workspace_id)
            return data(
                request,
                list_ideas(
                    session,
                    actor.workspace_id,
                    campaign_id,
                    pillar=pillar,
                    fmt=fmt,
                    eligible=eligible,
                    evidence_status=evidence_status,
                    source_mode=source_mode,
                ),
            )

    @app.post(f"{BASE}/campaigns/{{campaign_id}}/ideas/prepare-batch")
    def post_prepare_batch(
        request: Request,
        campaign_id: str,
        actor: Actor,
        body: PrepareBatchBody,
    ):
        claims(actor, "produce")
        with db(conf) as session:
            campaign = scoped(session, Campaign, campaign_id, actor.workspace_id)
            return data(request, prepare_batch_drafts(session, actor.workspace_id, actor.id, campaign, body.idea_ids))

    @app.get(f"{BASE}/ideas/{{idea_id}}")
    def get_idea(request: Request, idea_id: str, actor: Actor):
        with db(conf) as session:
            idea = scoped(session, CampaignIdea, idea_id, actor.workspace_id)
            cur = session.get(CampaignIdeaRevision, idea.current_revision_id) if idea.current_revision_id else None
            revs = list(
                session.scalars(
                    select(CampaignIdeaRevision)
                    .where(CampaignIdeaRevision.idea_id == idea.id)
                    .order_by(CampaignIdeaRevision.revision_number)
                )
            )
            return data(request, idea_dict(idea, cur, include_revisions=True, revisions=revs))

    @app.patch(f"{BASE}/ideas/{{idea_id}}")
    def patch_idea(
        request: Request,
        idea_id: str,
        actor: Actor,
        body: ReviseIdeaBody,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "produce")
        key_required(idempotency_key)
        with db(conf, write=True) as session:
            command = _command(session, actor, request, body, idempotency_key)
            if command.result is not None:
                return data(request, command.result)
            idea = scoped(session, CampaignIdea, idea_id, actor.workspace_id)
            updated = revise_idea(
                session,
                actor.workspace_id,
                idea,
                actor.id,
                expected_revision=body.expected_revision,
                changes=body.changes,
            )
            audit(
                session,
                actor.workspace_id,
                actor.id,
                "campaign.idea_revised",
                idea.id,
                revision=updated["current_revision_number"],
            )
            return _complete(session, command, request, updated)

    @app.patch(f"{BASE}/ideas/{{idea_id}}/evidence-status")
    def patch_idea_evidence_status(
        request: Request,
        idea_id: str,
        actor: Actor,
        body: EvidenceStatusBody,
    ):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            idea = scoped(session, CampaignIdea, idea_id, actor.workspace_id)
            revision = session.get(CampaignIdeaRevision, idea.current_revision_id)
            if (idea.pillar == 3 or (revision and revision.payload.get("required_footage"))) and body.status == "not_required":
                raise Error("EVIDENCE_REQUIRED", "Product demonstrations require real footage.", 409)
            if body.status == "cleared":
                claims(actor, "review")
                verify_recordings(session, actor, idea, ())
            idea.evidence_status = body.status
            idea.updated_at = now()
            session.flush()
            audit(session, actor.workspace_id, actor.id, "campaign.idea_evidence_status", idea.id, status=body.status, reason=body.reason)
            cur = session.get(CampaignIdeaRevision, idea.current_revision_id) if idea.current_revision_id else None
            return data(request, idea_dict(idea, cur))

    @app.post(f"{BASE}/ideas/{{idea_id}}/prepare")
    def post_prepare_idea(
        request: Request,
        idea_id: str,
        actor: Actor,
        body: PrepareIdeaBody | None = None,
    ):
        claims(actor, "produce")
        opts = body or PrepareIdeaBody()
        with db(conf) as session:
            idea = scoped(session, CampaignIdea, idea_id, actor.workspace_id)
            campaign = scoped(session, Campaign, idea.campaign_id, actor.workspace_id)
            hashes = opts.cleared_asset_hashes
            if idea.bank_id == "S25":
                hashes = []
                if idea.evidence_status == "cleared":
                    from .demo_evidence import resolve_recordings

                    records = resolve_recordings(session, conf, actor.workspace_id, idea)
                    hashes = sorted({span.source_sha256 for span, _ in records})
            return data(
                request,
                prepare_idea(
                    session,
                    actor.workspace_id,
                    actor.id,
                    campaign,
                    idea,
                    duration_seconds=opts.duration_seconds,
                    cleared_asset_hashes=hashes,
                    max_cost=opts.max_cost,
                ),
            )

    @app.get(f"{BASE}/ideas/{{idea_id}}/recordings")
    def list_recordings(request: Request, idea_id: str, actor: Actor):
        from .db import MediaAsset, Project
        from .projects import observed_details

        claims(actor, "produce")
        with db(conf) as session:
            scoped(session, CampaignIdea, idea_id, actor.workspace_id)
            assets = session.scalars(select(MediaAsset).join(Project, Project.id == MediaAsset.project_id).where(
                Project.workspace_id == actor.workspace_id, Project.is_draft.is_(False),
                MediaAsset.source_type == "upload", MediaAsset.mime.like("video/%"), MediaAsset.rights == "authorized_reuse",
            ).order_by(MediaAsset.created_at.desc()).limit(100))
            return data(request, [{
                "id": row.id, "label": row.label, "sha256": row.sha256,
                "url": f"{BASE}/projects/{row.project_id}/media/{row.id}",
                "duration_ms": round(float(observed_details(row)["duration_seconds"]) * 1000),
            } for row in assets if observed_details(row).get("duration_seconds")])

    @app.get(f"{BASE}/ideas/{{idea_id}}/evidence-spans")
    def get_idea_evidence_spans(request: Request, idea_id: str, actor: Actor):
        with db(conf) as session:
            scoped(session, CampaignIdea, idea_id, actor.workspace_id)
            rows = list(
                session.scalars(
                    select(EvidenceSpan).where(
                        EvidenceSpan.workspace_id == actor.workspace_id,
                        EvidenceSpan.idea_id == idea_id,
                    )
                )
            )
            return data(request, [evidence_dict(r) for r in rows])

    @app.post(f"{BASE}/ideas/{{idea_id}}/evidence-spans", status_code=201)
    def post_idea_evidence_span(
        request: Request,
        idea_id: str,
        actor: Actor,
        body: RecordEvidenceSpanBody,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "produce")
        key_required(idempotency_key)
        with db(conf, write=True) as session:
            command = _command(session, actor, request, body, idempotency_key)
            if command.result is not None:
                return data(request, command.result)
            scoped(session, CampaignIdea, idea_id, actor.workspace_id)
            if body.clearance_status == "cleared":
                claims(actor, "review")
            check_recording(session, actor, body)
            sp = record_evidence_span(
                session,
                workspace_id=actor.workspace_id,
                idea_id=idea_id,
                cleared_by=actor.id if body.clearance_status == "cleared" else None,
                **body.model_dump(),
            )
            audit(session, actor.workspace_id, actor.id, "evidence.span_recorded", sp.id, idea_id=idea_id)
            return _complete(session, command, request, evidence_dict(sp))

    def check_recording(session, actor, body):
        from .db import MediaAsset, Project
        from .projects import observed_details
        from .storage import artifact_path, file_hash

        asset = session.get(MediaAsset, body.source_artifact_id)
        if not asset:
            raise Error("NOT_FOUND", "Recording not found.", 404)
        project = scoped(session, Project, asset.project_id, actor.workspace_id)
        if project.is_draft:
            raise Error("EVIDENCE_MISMATCH", "Use a recording from a saved project.", 409)
        path = artifact_path(conf, f"{actor.workspace_id}/{asset.id}")
        duration = observed_details(asset).get("duration_seconds")
        if (asset.source_type != "upload" or not asset.mime.startswith("video/") or asset.rights != "authorized_reuse"
                or not duration or round(float(duration) * 1000) != body.source_duration_ms
                or body.source_sha256 != asset.sha256 or not path.is_file()
                or file_hash(path) != asset.sha256):
            raise Error("EVIDENCE_MISMATCH", "Use measured, authorised workspace media.", 409)

    def verify_recordings(session, actor, idea, required_events):
        mandatory = REQUIRED_S25_EVENTS if idea.bank_id == "S25" else ()
        result = verify_evidence_for_idea(
            session,
            workspace_id=actor.workspace_id,
            idea_id=idea.id,
            required_events=mandatory + tuple(required_events or ()),
        )
        from .db import User

        for span_id in result["span_ids"]:
            span = scoped(session, EvidenceSpan, span_id, actor.workspace_id)
            reviewer = scoped(session, User, span.cleared_by, actor.workspace_id)
            claims(reviewer, "review")
            check_recording(session, actor, span)
        return result

    @app.post(f"{BASE}/ideas/{{idea_id}}/verify-evidence")
    def post_verify_idea_evidence(request: Request, idea_id: str, actor: Actor, required_events: list[str] | None = None):
        with db(conf) as session:
            idea = scoped(session, CampaignIdea, idea_id, actor.workspace_id)
            result = verify_recordings(session, actor, idea, required_events)
            return data(request, result)

    @app.get(f"{BASE}/versions/{{version_id}}/comparison/{{span_id}}/{{side}}")
    def compare_frame(version_id: str, span_id: str, side: Literal["source", "final"], actor: Actor):
        import subprocess

        from fastapi import Response

        from .db import Artifact, Job, Version
        from .demo_evidence import cleared_recordings
        from .storage import artifact_path, file_hash

        claims(actor, "review")
        with db(conf) as session:
            version = session.get(Version, version_id)
            if not version:
                raise Error("NOT_FOUND", "Version not found.", 404)
            job = scoped(session, Job, version.job_id, actor.workspace_id)
            pair = next((p for p in version.provenance.get("evidence_pairs", []) if p["span_id"] == span_id), None)
            records = cleared_recordings(session, conf, actor.workspace_id, job.id)
            path = next((path for span, path in records if pair and span.id == span_id
                         and span.source_sha256 == pair["source_sha256"] and span.in_ms == pair["source_in_ms"]
                         and span.out_ms == pair["source_out_ms"] and span.event_tags == pair["events"]), None)
            if not path:
                raise Error("EVIDENCE_MISMATCH", "Comparison unavailable.", 409)
            if side == "final":
                art = session.scalar(select(Artifact).where(Artifact.version_id == version.id, Artifact.kind == "video"))
                if not art or not art.storage_key.startswith(actor.workspace_id + "/"):
                    raise Error("EVIDENCE_MISMATCH", "Final media unavailable.", 409)
                path = artifact_path(conf, art.storage_key)
                if file_hash(path) != version.sha256:
                    raise Error("EVIDENCE_MISMATCH", "Final media changed.", 409)
            offset = (pair[side+"_in_ms"] + pair[side+"_out_ms"]) / 2000
            frame = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-ss", str(offset),
                                             "-i", str(path), "-frames:v", "1", "-f", "image2pipe",
                                             "-vcodec", "png", "-"], timeout=30)
            if not frame:
                raise Error("EVIDENCE_MISMATCH", "Frame unavailable.", 409)
            return Response(frame, media_type="image/png", headers={"Cache-Control": "private, no-store"})

    @app.get(f"{BASE}/versions/{{version_id}}/cuts")
    def get_version_cuts(request: Request, version_id: str, actor: Actor):
        with db(conf) as session:
            rows = list(
                session.scalars(
                    select(CutSource).where(
                        CutSource.workspace_id == actor.workspace_id,
                        CutSource.parent_version_id == version_id,
                    )
                )
            )
            return data(request, [cut_dict(r) for r in rows])

    @app.post(f"{BASE}/versions/{{version_id}}/cuts", status_code=201)
    def post_version_cut(
        request: Request,
        version_id: str,
        actor: Actor,
        body: CreateCutBody,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "produce")
        key_required(idempotency_key)
        with db(conf, write=True) as session:
            command = _command(session, actor, request, body, idempotency_key)
            if command.result is not None:
                return data(request, command.result)
            from .db import Job, Version, lock_workspace

            lock_workspace(session, actor.workspace_id)
            version = session.get(Version, version_id)
            if not version:
                raise Error("NOT_FOUND", "Source version not found.", 404)
            job = scoped(session, Job, version.job_id, actor.workspace_id)
            if job.active_version_id != version.id or version.sha256 != body.parent_sha256:
                raise Error("CUT_PARENT_CHANGED", "Refresh the current master before cutting.", 409)
            probe = (version.qa or {}).get("ffprobe") or {}
            try:
                duration = round(float(probe["format"]["duration"]) * 1000)
            except (KeyError, ValueError, TypeError, OverflowError):
                raise Error("CUT_PROBE_REQUIRED", "Measure the parent media before cutting.", 409) from None
            for span in body.source_ranges:
                if set(span) != {"start_ms", "end_ms"} or span["end_ms"] > duration:
                    raise Error("CUT_RANGE_INVALID", "Select a range within the master.", 422)
            existing = session.scalar(select(CutSource).where(CutSource.child_version_id == body.child_version_id))
            if existing or session.get(Version, body.child_version_id):
                raise Error("CUT_CHILD_EXISTS", "This child identifier is already in use.", 409)
            from .db import JobIdeaLink

            link = session.scalar(select(JobIdeaLink).where(JobIdeaLink.workspace_id == actor.workspace_id,
                                                            JobIdeaLink.job_id == job.id))
            campaign = scoped(session, Campaign, link.campaign_id, actor.workspace_id) if link else None
            approved = (campaign.settings or {}).get("approved_logo") if campaign else None
            if "logo_png" in body.crop_spec:
                raise Error("CUT_BRAND_INVALID", "Manage the official logo in campaign settings.", 422)
            if approved:
                body.crop_spec["logo_png"] = approved["png"]
            row = create_cut_source(
                session,
                workspace_id=actor.workspace_id,
                parent_version_id=version_id,
                created_by=actor.id,
                **body.model_dump(),
            )
            audit(session, actor.workspace_id, actor.id, "cut.created", row.id, parent=version_id, child=row.child_version_id)
            return _complete(session, command, request, cut_dict(row))

    @app.post(f"{BASE}/versions/{{version_id}}/cuts/{{cut_id}}/render")
    def render_saved_cut(request: Request, version_id: str, cut_id: str, actor: Actor):
        from .cuts import render_cut
        from .db import Job, Version, lock_workspace

        claims(actor, "produce")
        with db(conf, write=True) as session:
            lock_workspace(session, actor.workspace_id)
            row = scoped(session, CutSource, cut_id, actor.workspace_id)
            parent = session.get(Version, version_id)
            if not parent or row.parent_version_id != version_id:
                raise Error("NOT_FOUND", "Cut parent not found.", 404)
            job = scoped(session, Job, parent.job_id, actor.workspace_id)
            child = render_cut(conf, session, row, parent, job, actor.id)
            return data(request, {"job_id": child.id, "version_id": child.active_version_id})

    @app.patch(f"{BASE}/campaigns/{{campaign_id}}/policy")
    def patch_campaign_policy(request: Request, campaign_id: str, actor: Actor, body: CampaignPolicyBody):
        claims(actor, "admin")
        with db(conf, write=True) as session:
            camp = scoped(session, Campaign, campaign_id, actor.workspace_id)
            from .db import lock_row

            camp = lock_row(session, Campaign, camp.id)
            logo_changed = False
            if body.logo_png is not None:
                from .portrait import canonical_logo

                logo = canonical_logo(camp.brand_name, body.logo_png)
                logo_changed = logo != (camp.settings or {}).get("approved_logo")
                if logo_changed:
                    from .db import uid

                    camp.brand_asset_id = uid()
                    camp.settings = (camp.settings or {}) | {"approved_logo": logo}
            if body.profile_readiness:
                camp.settings = (camp.settings or {}) | {"profile_readiness": body.profile_readiness.model_dump()}
            if body.business_calendar:
                from datetime import date

                calendar = body.business_calendar
                try:
                    if not set(calendar.workdays) <= set(range(7)) or calendar.start_hour >= calendar.end_hour:
                        raise ValueError
                    calendar.holidays = [date.fromisoformat(d).isoformat() for d in calendar.holidays]
                except ValueError:
                    raise Error("INVALID_CALENDAR", "Check workdays, hours and holiday dates.", 422) from None
                camp.settings = (camp.settings or {}) | {"business_calendar": calendar.model_dump()}
            for name in ("reply_owner_user_id", "reply_backup_user_id"):
                if name in body.model_fields_set and getattr(body, name) is None:
                    setattr(camp, name, None)
            session.flush()
            updated = update_campaign_policy(
                session,
                workspace_id=actor.workspace_id,
                campaign=camp,
                actor_roles=list(actor.roles),
                logo_changed=logo_changed,
                **body.model_dump(exclude={"business_calendar", "profile_readiness", "logo_png"}),
            )
            audit(session, actor.workspace_id, actor.id, "campaign.policy_updated", camp.id, policy_revision=updated.policy_revision)
            return data(request, campaign_dict(updated))

    @app.post(f"{BASE}/deliveries/{{variant_id}}/reserve", status_code=201)
    def post_reserve_delivery_slot(
        request: Request,
        variant_id: str,
        actor: Actor,
        body: ReserveReleaseBody,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "publish")
        key_required(idempotency_key)
        with db(conf, write=True) as session:
            command = _command(session, actor, request, body, idempotency_key)
            if command.result is not None:
                return data(request, command.result)
            from .db import Account, DeliveryVariant, JobIdeaLink

            variant = scoped(session, DeliveryVariant, variant_id, actor.workspace_id)
            link = session.scalar(select(JobIdeaLink).where(JobIdeaLink.workspace_id == actor.workspace_id,
                                                           JobIdeaLink.job_id == variant.job_id))
            if not link or link.campaign_id != body.campaign_id or variant.account_id != body.account_id:
                raise Error("RESERVATION_SCOPE", "Select the campaign and account bound to this variant.", 409)
            campaign = scoped(session, Campaign, link.campaign_id, actor.workspace_id)
            account = scoped(session, Account, body.account_id, actor.workspace_id)
            if (body.display_timezone != campaign.timezone or not campaign.approver_user_id
                    or account.id not in (campaign.allowed_account_ids or [])
                    or account.status != "ready" or not account.remote_account_id
                    or account.platform != variant.platform):
                raise Error("RESERVATION_POLICY", "Verify account, approver and campaign timezone.", 409)
            res = reserve_release_slot(
                session,
                workspace_id=actor.workspace_id,
                campaign_id=body.campaign_id,
                account_id=body.account_id,
                variant_id=variant_id,
                scheduled_at=body.scheduled_at,
                display_timezone=body.display_timezone,
                daily_cap=account.daily_publish_cap or 1,
                created_by=actor.id,
            )
            audit(session, actor.workspace_id, actor.id, "release.slot_reserved", res.id, variant_id=variant_id, utc=res.scheduled_at_utc)
            return _complete(session, command, request, reservation_dict(res))

    @app.patch(f"{BASE}/release-reservations/{{reservation_id}}")
    def patch_release_reservation(
        request: Request,
        reservation_id: str,
        actor: Actor,
        body: EditReservationBody,
    ):
        claims(actor, "publish")
        with db(conf, write=True) as session:
            res = edit_release_reservation(
                session,
                workspace_id=actor.workspace_id,
                reservation_id=reservation_id,
                expected_revision=body.expected_revision,
                new_scheduled_at=body.scheduled_at,
            )
            audit(session, actor.workspace_id, actor.id, "release.slot_edited", res.id, revision=res.revision)
            return data(request, reservation_dict(res))

    @app.delete(f"{BASE}/release-reservations/{{reservation_id}}")
    def delete_release_reservation(
        request: Request,
        reservation_id: str,
        actor: Actor,
        expected_revision: int = Query(..., ge=1),
    ):
        claims(actor, "publish")
        with db(conf, write=True) as session:
            res = cancel_release_reservation(
                session,
                workspace_id=actor.workspace_id,
                reservation_id=reservation_id,
                expected_revision=expected_revision,
            )
            audit(session, actor.workspace_id, actor.id, "release.slot_cancelled", res.id, revision=res.revision)
            return data(request, reservation_dict(res))

    @app.get(f"{BASE}/campaigns/{{campaign_id}}/operations")
    def get_campaign_operations(
        request: Request, campaign_id: str, actor: Actor,
        enquiries: str = Query("", max_length=36), incidents: str = Query("", max_length=36),
        releases: str = Query("", max_length=36),
    ):
        from .db import Account, CampaignCreativeRelease, CampaignEnquiry, CampaignIncident, User

        claims(actor, "produce")
        with db(conf) as session:
            campaign = scoped(session, Campaign, campaign_id, actor.workspace_id)

            def rows(model, fields):
                query = select(model).where(model.workspace_id == actor.workspace_id).order_by(model.id)
                return [{name: getattr(row, name) for name in fields.split()} for row in session.scalars(query)]

            next_page = {}

            def history(model, key, cursor, fields):
                records, next_page[key] = _history_page(session, model, actor.workspace_id, campaign.id, cursor, fields)
                return records

            return data(request, {
                "brand_name": campaign.brand_name,
                "logo_sha256": ((campaign.settings or {}).get("approved_logo") or {}).get("sha256"),
                "members": rows(User, "id email"),
                "approver": campaign.approver_user_id,
                "reviewers": [user.id for user in session.scalars(
                    select(User).where(User.workspace_id == actor.workspace_id)) if "reviewer" in user.roles],
                "accounts": rows(Account, "id name platform remote_account_id status") if "admin" in actor.roles else [],
                "allowed_accounts": campaign.allowed_account_ids if "admin" in actor.roles else [],
                "enquiries": history(CampaignEnquiry, "enquiries", enquiries, "id revision contact_ref owner_user_id backup_user_id reply_due_utc first_replied_at_utc booking_status"),
                "releases": history(CampaignCreativeRelease, "releases", releases, "creative_key bank_id pillar"),
                "incidents": history(CampaignIncident, "incidents", incidents, "id issue_date bank_id platform symptom minutes_lost fixed resolution evidence_ref environment"),
                "next_page": next_page if any(v != "-" for v in next_page.values()) else None,
                "calendar": (campaign.settings or {}).get("business_calendar"),
                "profile": (campaign.settings or {}).get("profile_readiness"),
                "owner": campaign.reply_owner_user_id, "backup": campaign.reply_backup_user_id,
                "admin": "admin" in actor.roles,
            })

    @app.post(f"{BASE}/campaigns/{{campaign_id}}/enquiries", status_code=201)
    def post_campaign_enquiry(
        request: Request,
        campaign_id: str,
        actor: Actor,
        body: RecordEnquiryBody,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "produce")
        key_required(idempotency_key)
        with db(conf, write=True) as session:
            command = _command(session, actor, request, body, idempotency_key)
            if command.result is not None:
                return data(request, command.result)
            scoped(session, Campaign, campaign_id, actor.workspace_id)
            row = record_enquiry(
                session,
                workspace_id=actor.workspace_id,
                campaign_id=campaign_id,
                **body.model_dump(),
            )
            audit(session, actor.workspace_id, actor.id, "campaign.enquiry_recorded", row.id, campaign_id=campaign_id)
            return _complete(session, command,
                request,
                {
                    "id": row.id,
                    "campaign_id": row.campaign_id,
                    "contact_ref": row.contact_ref,
                    "received_at_utc": row.received_at_utc,
                    "reply_due_utc": row.reply_due_utc,
                    "primary_creative_key": row.primary_creative_key,
                    "primary_pillar": row.primary_pillar,
                    "attribution_confidence": row.attribution_confidence,
                    "revision": row.revision,
                },
            )

    @app.patch(f"{BASE}/enquiries/{{enquiry_id}}")
    def patch_enquiry(request: Request, enquiry_id: str, actor: Actor, body: UpdateEnquiryBody):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            row = update_enquiry(
                session,
                workspace_id=actor.workspace_id,
                enquiry_id=enquiry_id,
                expected_revision=body.expected_revision,
                changes=body.changes,
            )
            return data(request, {"id": row.id, "revision": row.revision, "booking_ref": row.booking_ref, "booking_status": row.booking_status})

    @app.get(f"{BASE}/campaigns/{{campaign_id}}/weekly")
    def get_campaign_weekly(
        request: Request,
        campaign_id: str,
        actor: Actor,
        start_ist: str = Query(..., min_length=10),
        end_ist: str = Query(..., min_length=10),
    ):
        with db(conf) as session:
            scoped(session, Campaign, campaign_id, actor.workspace_id)
            return data(
                request,
                weekly_report(
                    session,
                    workspace_id=actor.workspace_id,
                    campaign_id=campaign_id,
                    start_ist=start_ist,
                    end_ist=end_ist,
                ),
            )

    @app.post(f"{BASE}/campaigns/{{campaign_id}}/incidents", status_code=201)
    def post_campaign_incident(request: Request, campaign_id: str, actor: Actor, body: RecordIncidentBody):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            scoped(session, Campaign, campaign_id, actor.workspace_id)
            from datetime import date

            try:
                date.fromisoformat(body.issue_date)
            except ValueError:
                raise Error("INCIDENT_DATE_INVALID", "Choose a valid date.", 422) from None
            if body.bank_id and not session.scalar(select(CampaignIdea.id).where(
                    CampaignIdea.campaign_id == campaign_id, CampaignIdea.workspace_id == actor.workspace_id,
                    CampaignIdea.bank_id == body.bank_id)):
                raise Error("NOT_FOUND", "Choose a video ID from this campaign.", 404)
            row = record_incident(
                session,
                workspace_id=actor.workspace_id,
                campaign_id=campaign_id,
                **body.model_dump(),
            )
            audit(session, actor.workspace_id, actor.id, "campaign.incident_recorded", row.id, env=row.environment)
            return data(request, {"id": row.id, "environment": row.environment, "minutes_lost": row.minutes_lost, "fixed": row.fixed})
