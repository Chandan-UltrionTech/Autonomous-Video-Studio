"""API routes for platform profiles, production quotes, delivery variants, usage forecasts, and operations capacity."""

from typing import Any

from fastapi import Header, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from .artifact_gc import run_artifact_gc
from .capacity import capacity_snapshot
from .contracts import CreateVideo, Error, GlobalScheduleInput, digest
from .db import (
    Account,
    DeliverySet,
    DeliveryVariant,
    Job,
    ProductionQuote,
    Project,
    Publication,
    Version,
    db,
    lock_workspace,
    now,
)
from .delivery import (
    approve_delivery_variant,
    enqueue_variant_publish,
    list_job_deliveries,
    queue_delivery_materialization,
    revoke_variant_approvals,
    variant_dict,
)
from .finance import (
    authorize_budget_reservation,
    create_production_quote,
    micro_to_usd,
    quote_dict,
    reconcile_invoice_adjustment,
    simulate_usage_scenario,
    usage_forecast_summary,
)
from .platform_profiles import list_platform_profiles
from .publication_policy import ensure_variant_mutable, retry_publication
from .storage import artifact_path
from .workflow import audit, scoped


class QuoteRequest(CreateVideo):
    ceiling_usd: float | None = Field(default=None, ge=0.1, le=500.0)


class CoverSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: str = Field(min_length=1, max_length=36)
    asset_sha256: str = Field(pattern="^[a-f0-9]{64}$")
    previous_sha256: str | None


class DeliveryApproveRequest(BaseModel):
    cover_sha256: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    model_config = ConfigDict(extra="forbid")

    asset_hash: str
    metadata: dict[str, Any] | None = None
    metadata_sha256: str | None = None
    account_id: str | None = None
    scheduled_at: str | None = None
    confirm_publish_policy: bool = True
    comments: str = Field(default="", max_length=1000)


class DeliverySetApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variant_ids: list[str] | None = None
    confirm_publish_policy: bool = True
    comments: str = Field(default="", max_length=1000)


class DeliveryMetadataPatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metadata: dict[str, Any]
    account_id: str | None = None


class DeliveryPublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: str | None = None
    scheduled_at: str | None = None
    use_global_schedule: bool = False


class UsageScenarioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    videos_per_day: int = Field(default=1, ge=1, le=500)
    duration_seconds: int = Field(default=45, ge=3, le=420)
    aspect_ratio: str | None = Field(default=None, pattern=r"^(9:16|16:9|1:1)$")
    production_profile: dict[str, Any] | None = None
    targets: list[dict[str, Any]] = Field(default_factory=list)
    stage1_provider: str = "openai"
    stage1_model: str = "gpt-5.4-mini"
    stage2_provider: str = "openai_agents"
    stage2_model: str = "gpt-6-sol"
    reasoning_effort: str | None = None
    retry_rate: float = Field(default=0.15, ge=0.0, le=2.0)
    voice_provider: str = "openai_realtime"


def register_production_readiness(app, conf, Actor):
    from .api import BASE, claims, data, fields, key_required

    def pub_data(session, row):
        from .distribution import publication_projection

        account = session.get(Account, row.account_id)
        return fields(
            row,
            "id job_id version_id review_id account_id status scheduled_at remote_post_id remote_url error created_at",
        ) | {
            "platform": account.platform if account else None,
            "account_name": account.name if account else None,
            "last_error": row.error,
            **(publication_projection(session, conf, row, account) if account else {}),
        }

    @app.get(f"{BASE}/production-profiles")
    def get_production_profiles(request: Request, actor: Actor):
        from .production_profiles import capability_response

        return data(request, capability_response(actor.workspace_id))

    @app.get(f"{BASE}/platform-profiles")
    def get_platform_profiles(request: Request, actor: Actor, include_legacy: bool = False):
        with db(conf, write=True) as session:
            return data(request, list_platform_profiles(session, actor.workspace_id, include_legacy=include_legacy))

    @app.post(f"{BASE}/production-quotes", status_code=201)
    def post_production_quote(request: Request, actor: Actor, body: QuoteRequest):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            if body.project_id:
                scoped(session, Project, body.project_id, actor.workspace_id)
            req_payload = body.model_dump(exclude={"ceiling_usd"}, exclude_unset=True)
            cv = CreateVideo.model_validate(req_payload)
            row = create_production_quote(
                session,
                workspace_id=actor.workspace_id,
                user_id=actor.id,
                project_id=cv.project_id,
                request=cv,
                ceiling_usd=body.ceiling_usd,
                conf=conf,
            )
            audit(session, actor.workspace_id, actor.id, "quote.created", row.id, expected_usd=round(row.expected_micro_usd / 1_000_000, 4))
            return data(request, quote_dict(row))

    @app.post(f"{BASE}/production-quotes/{{quote_id}}/authorize")
    def post_authorize_quote(
        request: Request,
        quote_id: str,
        actor: Actor,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "produce")
        key = key_required(idempotency_key)
        with db(conf, write=True) as session:
            quote = scoped(session, ProductionQuote, quote_id, actor.workspace_id)
            res = authorize_budget_reservation(
                session,
                workspace_id=actor.workspace_id,
                project_id=quote.project_id,
                job_id=None,
                quote_id=quote.id,
                amount_micro_usd=int(quote.ceiling_micro_usd or quote.expected_micro_usd),
                idempotency_key=f"quote-auth:{quote.id}:{key}",
                actor_id=actor.id,
            )
            audit(session, actor.workspace_id, actor.id, "quote.authorized", quote.id, reservation_id=res.id)
            return data(
                request,
                quote_dict(quote)
                | {
                    "reservation_id": res.id,
                    "reserved_usd": round(res.reserved_micro_usd / 1_000_000, 6),
                },
            )

    @app.get(f"{BASE}/jobs/{{job_id}}/deliveries")
    @app.get(f"{BASE}/videos/{{job_id}}/deliveries")
    def get_job_deliveries(request: Request, job_id: str, actor: Actor):
        with db(conf) as session:
            return data(request, list_job_deliveries(session, actor.workspace_id, job_id, conf=conf))

    @app.post(f"{BASE}/jobs/{{job_id}}/deliveries/recover", status_code=202)
    def recover_job_deliveries(request: Request, actor: Actor, job_id: str):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            lock_workspace(session, actor.workspace_id)
            job = scoped(session, Job, job_id, actor.workspace_id)
            version = session.get(Version, job.active_version_id) if job.active_version_id else None
            if version is None:
                raise Error("DELIVERY_SOURCE_REQUIRED", "A rendered source version is required.", 409)
            operation = queue_delivery_materialization(session, job, version, retry=True)
            audit(session, actor.workspace_id, actor.id, "delivery.recovery_requested", job.id, version_id=version.id)
            return data(request, fields(operation, "id status attempts error"))

    @app.get(f"{BASE}/deliveries/{{variant_id}}/media")
    def get_delivery_media(variant_id: str, actor: Actor, download: bool = False):
        with db(conf) as session:
            variant = scoped(session, DeliveryVariant, variant_id, actor.workspace_id)
            path = artifact_path(conf, variant.storage_key)
            if not path.is_file():
                raise Error("ARTIFACT_MISSING", "Deliverable video missing from storage.", 404)
            filename = f"{variant.platform}-{variant.surface}-{variant.width}x{variant.height}.mp4"
            return FileResponse(
                path,
                media_type="video/mp4",
                filename=filename,
                content_disposition_type="attachment" if download else "inline",
            )

    def cover_target(session, actor, variant_id):
        from .db import JobIdeaLink

        variant = scoped(session, DeliveryVariant, variant_id, actor.workspace_id)
        if (variant.platform != "youtube" or variant.surface != "standard"
                or not session.scalar(select(JobIdeaLink.id).where(
                    JobIdeaLink.job_id == variant.job_id, JobIdeaLink.workspace_id == actor.workspace_id))):
            raise Error("INVALID_COVER", "Choose a campaign YouTube master.", 422)
        return variant

    @app.get(f"{BASE}/deliveries/{{variant_id}}/cover-options")
    def cover_options(variant_id: str, request: Request, actor: Actor):
        from .db import MediaAsset

        claims(actor, "produce")
        with db(conf) as session:
            cover_target(session, actor, variant_id)
            rows = session.scalars(select(MediaAsset).join(Project, Project.id == MediaAsset.project_id).where(
                Project.workspace_id == actor.workspace_id, Project.is_draft.is_(False),
                MediaAsset.mime.in_(("image/png", "image/jpeg")), MediaAsset.rights == "authorized_reuse",
                MediaAsset.size <= 2_000_000,
            ).order_by(MediaAsset.created_at.desc()).limit(100))
            return data(request, [{"id": row.id, "label": row.label, "sha256": row.sha256,
                                   "url": f"{BASE}/projects/{row.project_id}/media/{row.id}"} for row in rows])

    @app.patch(f"{BASE}/deliveries/{{variant_id}}/cover")
    def select_cover(variant_id: str, request: Request, actor: Actor, body: CoverSelection):
        from .campaign_cover import check_source, read_cover
        from .db import ReleaseReservation, lock_row

        claims(actor, "produce")
        with db(conf, write=True) as session:
            lock_workspace(session, actor.workspace_id)
            variant = cover_target(session, actor, variant_id)
            variant = lock_row(session, DeliveryVariant, variant.id)
            if variant.cover_sha256 != body.previous_sha256:
                raise Error("APPROVAL_STALE", "Refresh the current cover.", 409)
            if variant.status not in {"approved", "ready_for_approval", "export_only"}:
                raise Error("RELEASE_IN_PROGRESS", "Cancel any schedule before changing the cover.", 409)
            ensure_variant_mutable(session, variant_id)
            metadata = dict(variant.metadata_json or {}) | {"campaign_cover_asset": body.asset_id}
            variant.cover_storage_key = f"{actor.workspace_id}/{body.asset_id}"
            variant.cover_sha256 = body.asset_sha256
            check_source(session, variant, metadata)
            read_cover(conf, variant.cover_storage_key, variant.cover_sha256)
            revoke_variant_approvals(session, job_id=variant.job_id, variant_ids=[variant.id])
            for slot in session.scalars(select(ReleaseReservation).where(
                    ReleaseReservation.variant_id == variant.id, ReleaseReservation.status == "held").with_for_update()):
                slot.approval_hash = None
                slot.revision += 1
            variant.metadata_json = metadata
            variant.metadata_sha256 = digest(metadata)
            variant.status = "ready_for_approval" if variant.account_id else "export_only"
            variant.updated_at = now()
            audit(session, actor.workspace_id, actor.id, "delivery_variant.cover_selected", variant.id,
                  sha256=variant.cover_sha256)
            session.flush()
            return data(request, variant_dict(session, variant, conf=conf))

    @app.get(f"{BASE}/deliveries/{{variant_id}}/cover")
    def get_delivery_cover(variant_id: str, actor: Actor, download: bool = False):
        with db(conf) as session:
            variant = scoped(session, DeliveryVariant, variant_id, actor.workspace_id)
            if not variant.cover_storage_key:
                raise Error("NOT_FOUND", "No cover image available for this deliverable.", 404)
            path = artifact_path(conf, variant.cover_storage_key)
            if not path.is_file():
                raise Error("ARTIFACT_MISSING", "Cover image missing from storage.", 404)
            from .storage import file_hash

            if file_hash(path) != variant.cover_sha256:
                raise Error("APPROVAL_STALE", "Cover bytes have changed.", 409)
            with path.open("rb") as stream:
                png = stream.read(8) == b"\x89PNG\r\n\x1a\n"
            return FileResponse(
                path,
                headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
                media_type="image/png" if png else "image/jpeg",
                filename=f"{variant.platform}-{variant.surface}-cover.{'png' if png else 'jpg'}",
                content_disposition_type="attachment" if download else "inline",
            )

    @app.get(f"{BASE}/deliveries/{{variant_id}}/captions")
    def get_delivery_captions(variant_id: str, actor: Actor, download: bool = False):
        with db(conf) as session:
            variant = scoped(session, DeliveryVariant, variant_id, actor.workspace_id)
            if not variant.captions_storage_key:
                raise Error("NOT_FOUND", "No captions available for this deliverable.", 404)
            path = artifact_path(conf, variant.captions_storage_key)
            if not path.is_file():
                raise Error("ARTIFACT_MISSING", "Captions file missing from storage.", 404)
            return FileResponse(
                path,
                media_type="text/vtt",
                filename=f"{variant.platform}-{variant.surface}-captions.vtt",
                content_disposition_type="attachment" if download else "inline",
            )

    @app.patch(f"{BASE}/deliveries/{{variant_id}}/metadata")
    def patch_delivery_metadata(variant_id: str, request: Request, actor: Actor, body: DeliveryMetadataPatchRequest):
        claims(actor, "produce")
        with db(conf, write=True) as session:
            lock_workspace(session, actor.workspace_id)
            variant = scoped(session, DeliveryVariant, variant_id, actor.workspace_id)
            if "campaign_cover_asset" in body.metadata:
                raise Error("INVALID_COVER", "Use the cover picker to select an image.", 422)
            merged = dict(variant.metadata_json or {}) | body.metadata
            new_hash = digest(merged)
            if new_hash != variant.metadata_sha256 or (body.account_id and body.account_id != variant.account_id):
                ensure_variant_mutable(session, variant.id)
                if body.account_id is not None:
                    account = scoped(session, Account, body.account_id, actor.workspace_id)
                    if account.status != "ready" or account.platform != variant.platform:
                        raise Error("PUBLISH_ACCOUNT_INVALID", "Reconnect a destination for this platform.", 422)
                revoke_variant_approvals(session, job_id=variant.job_id, variant_ids=[variant.id])
                variant.metadata_json = merged
                variant.metadata_sha256 = new_hash
                if body.account_id is not None:
                    variant.account_id = body.account_id
                if variant.status == "approved":
                    variant.status = "export_only" if not variant.account_id else "ready_for_approval"
                variant.updated_at = now()
                audit(session, actor.workspace_id, actor.id, "delivery_variant.metadata_updated", variant.id)
            return data(request, variant_dict(session, variant, conf=conf))

    @app.post(f"{BASE}/deliveries/{{variant_id}}/approve")
    def post_approve_delivery(
        variant_id: str,
        request: Request,
        actor: Actor,
        body: DeliveryApproveRequest,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "review")
        key = key_required(idempotency_key)
        meta = dict(body.metadata) if body.metadata else None
        if body.scheduled_at is not None:
            meta = (meta or {}) | {"scheduled_at": body.scheduled_at}
        with db(conf, write=True) as session:
            variant = scoped(session, DeliveryVariant, variant_id, actor.workspace_id)
            approval = approve_delivery_variant(
                session,
                conf,
                variant=variant,
                actor=actor,
                asset_hash=body.asset_hash,
                cover_sha256=body.cover_sha256,
                metadata=meta,
                metadata_sha256=body.metadata_sha256,
                account_id=body.account_id,
                confirm_publish_policy=body.confirm_publish_policy,
                comments=body.comments,
                idempotency_key=key,
            )
            return data(request, variant_dict(session, variant, conf=conf) | {"approval_id": approval.id})

    @app.post(f"{BASE}/delivery-sets/{{delivery_set_id}}/approve")
    def post_approve_delivery_set(
        delivery_set_id: str,
        request: Request,
        actor: Actor,
        body: DeliverySetApproveRequest,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "review")
        key = key_required(idempotency_key)
        with db(conf, write=True) as session:
            dset = scoped(session, DeliverySet, delivery_set_id, actor.workspace_id)
            variants = list(
                session.scalars(select(DeliveryVariant).where(DeliveryVariant.delivery_set_id == dset.id))
            )
            if body.variant_ids is not None:
                allowed = set(body.variant_ids)
                variants = [v for v in variants if v.id in allowed]
            approved_ids = []
            for v in variants:
                if not (v.qa_json or {}).get("passed"):
                    continue
                if v.account_id is None:
                    continue
                approve_delivery_variant(
                    session,
                    conf,
                    variant=v,
                    actor=actor,
                    asset_hash=v.media_sha256,
                    metadata=None,
                    metadata_sha256=v.metadata_sha256,
                    account_id=v.account_id,
                    confirm_publish_policy=body.confirm_publish_policy,
                    comments=body.comments,
                    idempotency_key=f"{key}:{v.id}",
                )
                approved_ids.append(v.id)
            return data(request, {"delivery_set_id": dset.id, "approved_variant_ids": approved_ids, "status": dset.status})

    @app.post(f"{BASE}/deliveries/{{variant_id}}/publish", status_code=202)
    def post_publish_delivery(
        variant_id: str,
        request: Request,
        actor: Actor,
        body: DeliveryPublishRequest,
        idempotency_key: str | None = Header(default=None),
    ):
        claims(actor, "publish")
        key = key_required(idempotency_key)
        with db(conf, write=True) as session:
            variant = scoped(session, DeliveryVariant, variant_id, actor.workspace_id)
            pub, outbox = enqueue_variant_publish(
                session,
                conf,
                variant=variant,
                actor=actor,
                account_id=body.account_id,
                scheduled_at=body.scheduled_at,
                idempotency_key=key,
                use_global_schedule=body.use_global_schedule,
            )
            return data(
                request,
                pub_data(session, pub)
                | {
                    "delivery_variant_id": variant.id,
                    "outbox_message_id": outbox.id if outbox else None,
                    "outbox_status": outbox.status if outbox else None,
                },
            )

    @app.post(f"{BASE}/deliveries/{{variant_id}}/retry-publish", status_code=202)
    def post_retry_delivery_publish(variant_id: str, request: Request, actor: Actor):
        claims(actor, "publish")
        with db(conf, write=True) as session:
            lock_workspace(session, actor.workspace_id)
            variant = scoped(session, DeliveryVariant, variant_id, actor.workspace_id)
            pub = session.scalar(
                select(Publication)
                .where(Publication.delivery_variant_id == variant.id)
                .order_by(Publication.created_at.desc())
                .limit(1)
            )
            if pub is None:
                raise Error("NOT_FOUND", "No publication attempt exists for this deliverable.", 404)
            if pub.status == "published":
                return data(request, pub_data(session, pub) | {"delivery_variant_id": variant.id})
            pub = retry_publication(session, conf, pub, variant.platform)
            return data(request, pub_data(session, pub) | {"delivery_variant_id": variant.id})

    @app.get(f"{BASE}/usage/forecast")
    def get_usage_forecast(
        request: Request,
        actor: Actor,
        project_id: str | None = None,
        tz: str = Query(default="UTC"),
    ):
        with db(conf) as session:
            if project_id:
                scoped(session, Project, project_id, actor.workspace_id)
            return data(
                request,
                usage_forecast_summary(
                    session,
                    workspace_id=actor.workspace_id,
                    project_id=project_id,
                    tz_name=tz,
                ),
            )

    @app.post(f"{BASE}/usage/scenarios")
    def post_usage_scenario(request: Request, actor: Actor, body: UsageScenarioRequest):
        with db(conf, write=True) as session:
            return data(
                request,
                simulate_usage_scenario(
                    session,
                    workspace_id=actor.workspace_id,
                    videos_per_day=body.videos_per_day,
                    duration_seconds=body.duration_seconds,
                    targets=body.targets,
                    stage1_provider=body.stage1_provider,
                    stage1_model=body.stage1_model,
                    stage2_provider=body.stage2_provider,
                    stage2_model=body.stage2_model,
                    reasoning_effort=body.reasoning_effort,
                    retry_rate=body.retry_rate,
                    voice_provider=body.voice_provider,
                    aspect_ratio=body.aspect_ratio,
                    production_profile=body.production_profile,
                ),
            )

    @app.get(f"{BASE}/operations/capacity")
    def get_operations_capacity(request: Request, actor: Actor):
        with db(conf) as session:
            return data(request, capacity_snapshot(session, actor.workspace_id))

    @app.post(f"{BASE}/operations/artifacts/gc")
    def post_operations_artifact_gc(
        request: Request,
        actor: Actor,
        dry_run: bool = True,
        grace_seconds: int = Query(default=3600, ge=0, le=604800),
        quarantine_seconds: int = Query(default=86400, ge=0, le=2592000),
    ):
        claims(actor, "admin")
        report = run_artifact_gc(
            conf,
            dry_run=dry_run,
            grace_seconds=grace_seconds,
            quarantine_seconds=quarantine_seconds,
        )
        with db(conf, write=True) as session:
            audit(
                session,
                actor.workspace_id,
                actor.id,
                "artifacts.gc",
                "workspace",
                dry_run=dry_run,
                orphan_candidates=len(report["orphan_candidates"]),
                quarantined=len(report["quarantined"]),
                deleted=len(report["deleted"]),
            )
        return data(request, report)

    class InvoiceReconcileBody(BaseModel):
        model_config = ConfigDict(extra="forbid")

        invoice_ref: str = Field(min_length=1, max_length=120)
        actual_cost_usd: float = Field(ge=0.0, le=10000.0)
        currency: str = Field(default="USD", min_length=3, max_length=10)
        fx_rate: float = Field(default=1.0, gt=0.0, le=10000.0)
        provider_units: dict[str, Any] | None = None

    @app.post(f"{BASE}/operations/billable-events/{{event_id}}/reconcile")
    def post_reconcile_billable_event(
        request: Request,
        actor: Actor,
        event_id: str,
        body: InvoiceReconcileBody,
    ):
        claims(actor, "admin")
        with db(conf, write=True) as session:
            ev = reconcile_invoice_adjustment(
                session,
                workspace_id=actor.workspace_id,
                event_id=event_id,
                invoice_ref=body.invoice_ref,
                actual_cost_usd=body.actual_cost_usd,
                currency=body.currency,
                fx_rate=body.fx_rate,
                provider_units=body.provider_units,
            )
            audit(
                session,
                actor.workspace_id,
                actor.id,
                "billable_event.invoice_reconciled",
                ev.id,
                invoice_ref=body.invoice_ref,
                cost_usd=micro_to_usd(ev.cost_micro_usd),
            )
            return data(
                request,
                {
                    "id": ev.id,
                    "event_key": ev.event_key,
                    "cost_usd": micro_to_usd(ev.cost_micro_usd),
                    "cost_basis": ev.cost_basis,
                    "reconciliation_version": ev.reconciliation_version,
                    "state": ev.state,
                    "usage_metrics": ev.usage_metrics,
                },
            )

    @app.get(f"{BASE}/schedules/global")
    def get_workspace_global_schedules(request: Request, actor: Actor):
        from .scheduling import get_global_schedules

        with db(conf) as session:
            return data(request, get_global_schedules(session, actor.workspace_id))

    @app.put(f"{BASE}/schedules/global/{{format_class}}")
    def put_workspace_global_schedule(
        request: Request,
        actor: Actor,
        format_class: str,
        body: GlobalScheduleInput,
    ):
        from .scheduling import upsert_global_schedule

        claims(actor, "admin")
        with db(conf, write=True) as session:
            return data(
                request,
                upsert_global_schedule(session, actor.workspace_id, actor.id, format_class, body),
            )

    @app.get(f"{BASE}/schedules/global/next-slot")
    def get_next_global_slot(
        request: Request,
        actor: Actor,
        account_id: str = Query(..., min_length=1, max_length=36),
        format_class: str = Query(..., pattern=r"^(shorts|long_form)$"),
    ):
        from .scheduling import next_open_slot

        with db(conf) as session:
            slot = next_open_slot(session, actor.workspace_id, account_id, format_class)
            return data(request, {"account_id": account_id, "format_class": format_class, "next_slot_utc": slot})
