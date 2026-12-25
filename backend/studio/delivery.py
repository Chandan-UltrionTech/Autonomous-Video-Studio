"""Multi-platform DeliverySet, DeliveryVariant adaptation, scoped approval, and durable publish outbox."""

from __future__ import annotations

from datetime import timedelta
from hmac import compare_digest
from pathlib import Path
from subprocess import SubprocessError
from tempfile import TemporaryDirectory
from threading import Event, Thread
from typing import Any

from sqlalchemy import func, or_, select

from studio import spending

from .contracts import Error, digest, utcnow
from .db import (
    Account,
    Artifact,
    DeliveryApproval,
    DeliverySet,
    DeliveryVariant,
    Job,
    OutboxMessage,
    OutputPlan,
    ProductionTarget,
    Publication,
    Version,
    Workspace,
    db,
    lock_row,
    lock_workspace,
    now,
    uid,
    with_skip_locked,
)
from .media.qa import validate_variant_against_profile
from .media.sandbox_runner import rerender_authored_project
from .platform_profiles import (
    build_render_fingerprint,
    determine_adaptation_strategy,
    profile_dict,
    resolve_profile,
    resolve_target_dimensions,
)
from .publication_policy import ensure_variant_mutable, freeze_release
from .storage import artifact_path, file_hash, store_file
from .workflow import audit, job_event, scoped


def _primary_media_info(version: Version) -> tuple[int, int, float, str, int]:
    ffprobe = (version.qa or {}).get("ffprobe") or {}
    streams = ffprobe.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    w = int(v.get("width") or 720)
    h = int(v.get("height") or 1280)
    rate_raw = str(v.get("avg_frame_rate") or "30/1")
    if "/" in rate_raw:
        num, den = rate_raw.split("/", 1)
        fps = float(num) / max(1.0, float(den))
    else:
        fps = float(rate_raw or 30.0)
    codec = str(v.get("codec_name") or "h264")
    dur_ms = round(float((ffprobe.get("format") or {}).get("duration") or 0.0) * 1000)
    return w, h, round(fps, 3), codec, dur_ms


def _default_target_metadata(job: Job, version: Version, target: ProductionTarget) -> dict[str, Any]:
    desired = dict(target.desired_metadata or {})
    pub_spec = (version.spec or job.spec or {}).get("publishing") or {}
    v_meta = version.metadata_ or {}
    title = desired.get("title") or pub_spec.get("suggested_title") or v_meta.get("title") or job.topic or "Untitled video"
    caption = desired.get("caption") or pub_spec.get("suggested_caption") or v_meta.get("caption") or ""
    hashtags = desired.get("hashtags") or pub_spec.get("hashtags") or []
    profile = target.profile_snapshot or {}
    acct_req = profile.get("account_requirements") or {}
    allowed_privacy = acct_req.get("privacy_options") or ["private", "unlisted", "public"]
    privacy = desired.get("privacy") or v_meta.get("privacy") or ("public" if "private" not in allowed_privacy else "private")
    if privacy not in allowed_privacy:
        privacy = allowed_privacy[0]
    return {
        "title": str(title)[:100],
        "caption": str(caption)[:2200],
        "hashtags": list(hashtags)[:30],
        "privacy": privacy,
        "made_for_kids": bool(desired.get("made_for_kids", v_meta.get("made_for_kids", False))),
        "contains_synthetic_media": bool(desired.get("contains_synthetic_media", v_meta.get("contains_synthetic_media", True))),
        "scheduled_at": desired.get("scheduled_at"),
    }


def _ensure_targets_for_job(session, job: Job, version: Version) -> list[ProductionTarget]:
    existing = list(
        session.scalars(
            select(ProductionTarget)
            .where(ProductionTarget.job_id == job.id, ProductionTarget.workspace_id == job.workspace_id)
            .order_by(ProductionTarget.selection_order, ProductionTarget.created_at)
        )
    )
    if existing:
        return existing

    # Derive targets from legacy config if none were materialized at enqueue
    cfg = job.config or {}
    account_ids = (cfg.get("stage3") or {}).get("destination_account_ids") or []
    aspect = (job.applied or {}).get("aspect_ratio") or cfg.get("aspect_ratio") or "9:16"
    created: list[ProductionTarget] = []
    if account_ids:
        for idx, acc_id in enumerate(account_ids):
            acc = session.get(Account, acc_id)
            if acc is None or acc.workspace_id != job.workspace_id:
                continue
            surface = "reels" if acc.platform == "instagram" else ("standard" if aspect == "16:9" else "shorts")
            prof = resolve_profile(session, platform=acc.platform, surface=surface)
            row = ProductionTarget(
                id=uid(),
                workspace_id=job.workspace_id,
                job_id=job.id,
                platform_profile_id=prof.id,
                profile_snapshot=profile_dict(prof),
                profile_snapshot_hash=prof.profile_hash,
                publish_account_id=acc.id,
                export_only=False,
                desired_metadata={},
                selection_order=idx,
                status="planned",
                created_at=now(),
                updated_at=now(),
            )
            session.add(row)
            created.append(row)
    if not created:
        prof = resolve_profile(
            session,
            platform="youtube" if aspect == "16:9" else "legacy",
            surface="standard" if aspect == "16:9" else "legacy_9x16",
        )
        row = ProductionTarget(
            id=uid(),
            workspace_id=job.workspace_id,
            job_id=job.id,
            platform_profile_id=prof.id,
            profile_snapshot=profile_dict(prof),
            profile_snapshot_hash=prof.profile_hash,
            publish_account_id=None,
            export_only=True,
            desired_metadata={},
            selection_order=0,
            status="planned",
            created_at=now(),
            updated_at=now(),
        )
        session.add(row)
        created.append(row)
    session.flush()
    return created


def materialize_delivery_set(
    conf,
    session,
    *,
    job: Job,
    version: Version,
    allow_rerender: bool = True,
) -> DeliverySet:
    """Create an immutable DeliverySet and validated DeliveryVariants for a rendered Version."""
    lock_row(session, Job, job.id)
    targets, artifacts, dset, existing = _delivery_inputs(session, job, version)
    created = _build_delivery_variants(conf, job, version, targets, artifacts, dset, existing, allow_rerender, [])
    return _save_delivery_variants(session, dset, version, targets, existing, created)


def _delivery_inputs(session, job, version):
    targets = _ensure_targets_for_job(session, job, version)
    artifacts = {
        art.kind: art
        for art in session.scalars(select(Artifact).where(Artifact.version_id == version.id))
    }
    dset = session.scalar(select(DeliverySet).where(
        DeliverySet.job_id == job.id, DeliverySet.source_version_id == version.id,
    ).order_by(DeliverySet.set_number.desc()).limit(1))
    if dset is None:
        set_num = session.scalar(select(func.coalesce(func.max(DeliverySet.set_number), 0)).where(
            DeliverySet.job_id == job.id,
        )) + 1
        dset = DeliverySet(
            id=uid(), workspace_id=job.workspace_id, job_id=job.id, source_version_id=version.id,
            set_number=set_num, status="qa_pending", manifest_json={}, manifest_sha256="", created_at=now(),
        )
        session.add(dset)
        session.flush()
    existing = list(session.scalars(select(DeliveryVariant).where(DeliveryVariant.delivery_set_id == dset.id)))
    return targets, artifacts, dset, existing


def _build_delivery_variants(conf, job, version, targets, artifacts, dset, existing, allow_rerender, created_keys):
    existing_ids = {row.target_id for row in existing}
    if all(target.id in existing_ids for target in targets):
        return []
    video_art = artifacts.get("video")
    if video_art is None:
        raise Error("ARTIFACT_MISSING", "Source version has no rendered video artifact.", 404)
    thumb_art = artifacts.get("thumbnail")
    captions_art = artifacts.get("captions")
    project_art = artifacts.get("project") or artifacts.get("agent_project")

    primary_video_path = artifact_path(conf, video_art.storage_key)
    base_w, base_h, base_fps, base_codec, _ = _primary_media_info(version)
    render_cfg = (job.applied or {}).get("render") or {}
    base_crf = int(render_cfg.get("crf", 22))
    speech_expected = bool(render_cfg.get("narration", True))

    # Physical render cache keyed by render_fingerprint -> {storage_key, sha256, size, path, cover_*, captions_*, base_qa}
    render_cache: dict[str, dict[str, Any]] = {}
    base_fp = build_render_fingerprint(
        source_version_sha=version.sha256,
        width=base_w,
        height=base_h,
        fps=round(base_fps),
        codec=base_codec,
        crf=base_crf,
        narration=bool(render_cfg.get("narration", True)),
        caption=bool(render_cfg.get("caption", True)),
        music=str(render_cfg.get("music", "auto")),
        aspect_ratio="16:9" if base_w > base_h else ("1:1" if base_w == base_h else "9:16"),
    )
    render_cache[base_fp] = {
        "storage_key": video_art.storage_key,
        "media_sha256": video_art.sha256,
        "file_size": video_art.size,
        "path": primary_video_path,
        "cover_storage_key": thumb_art.storage_key if thumb_art else None,
        "cover_sha256": thumb_art.sha256 if thumb_art else None,
        "captions_storage_key": captions_art.storage_key if captions_art else None,
        "captions_sha256": captions_art.sha256 if captions_art else None,
        "base_qa": version.qa,
    }

    for row in existing:
        if (row.qa_json or {}).get("passed"):
            stored = artifact_path(conf, row.storage_key)
            if stored.is_file() and compare_digest(file_hash(stored), row.media_sha256):
                render_cache[row.render_fingerprint] = {
                    "storage_key": row.storage_key, "media_sha256": row.media_sha256, "file_size": row.file_size,
                    "path": stored, "cover_storage_key": row.cover_storage_key, "cover_sha256": row.cover_sha256,
                    "captions_storage_key": row.captions_storage_key, "captions_sha256": row.captions_sha256,
                    "base_qa": None,
                }
    created = []
    for target in targets:
        if target.id in existing_ids:
            continue
        prof_snap = target.profile_snapshot or {}
        tw, th, taspect = resolve_target_dimensions(
            type("P", (), {"recommended_output": prof_snap.get("recommended_output") or {}})(),
            {"width": base_w, "height": base_h},
        )
        # If legacy_9x16, preserve actual rendered dimensions
        if prof_snap.get("platform") == "legacy":
            tw, th = base_w, base_h
            taspect = "9:16"
        tfps = round(base_fps)
        strategy = determine_adaptation_strategy(
            canonical_width=base_w,
            canonical_height=base_h,
            target_width=tw,
            target_height=th,
        )
        fp = build_render_fingerprint(
            source_version_sha=version.sha256,
            width=tw,
            height=th,
            fps=tfps,
            codec=base_codec,
            crf=base_crf,
            narration=bool(render_cfg.get("narration", True)),
            caption=bool(render_cfg.get("caption", True)),
            music=str(render_cfg.get("music", "auto")),
            aspect_ratio=taspect,
        )

        if fp in render_cache:
            media = render_cache[fp]
            if strategy != "reuse_encode" and (tw, th) == (base_w, base_h):
                strategy = "reuse_encode"
        elif allow_rerender and project_art is not None:
            proj_zip_path = artifact_path(conf, project_art.storage_key)
            if not proj_zip_path.is_file():
                raise Error("ARTIFACT_MISSING", "Saved project.zip missing for target adaptation.", 404)
            if not compare_digest(file_hash(proj_zip_path), project_art.sha256):
                raise Error("ARTIFACT_INVALID", "The stored source project no longer matches its immutable hash.", 409)
            with TemporaryDirectory(prefix="avs-adapt-") as tmp_dir:
                out_dir = Path(tmp_dir) / "out"
                rendered = rerender_authored_project(
                    proj_zip_path,
                    out_dir,
                    motion_cache=conf.data_dir / "motion-cache" / job.workspace_id / job.id,
                    options={
                        "width": tw,
                        "height": th,
                        "fps": tfps,
                        "crf": base_crf,
                        "codec": "h264",
                        "preset": (job.config or {}).get("generation", {}).get("preset", "balanced"),
                        "narration": bool(render_cfg.get("narration", True)),
                        "caption": bool(render_cfg.get("caption", True)),
                        "music": str(render_cfg.get("music", "auto")),
                    },
                )
                v_file = rendered["files"]["video"]
                v_key = f"{job.workspace_id}/{uid()}"
                created_keys.append(v_key)
                v_sha, v_size = store_file(conf, v_key, v_file)
                c_key = c_sha = None
                if "thumbnail" in rendered["files"]:
                    c_key = f"{job.workspace_id}/{uid()}"
                    created_keys.append(c_key)
                    c_sha, _ = store_file(conf, c_key, rendered["files"]["thumbnail"])
                cap_key = cap_sha = None
                if "captions" in rendered["files"]:
                    cap_key = f"{job.workspace_id}/{uid()}"
                    created_keys.append(cap_key)
                    cap_sha, _ = store_file(conf, cap_key, rendered["files"]["captions"])
                media = {
                    "storage_key": v_key,
                    "media_sha256": v_sha,
                    "file_size": v_size,
                    "path": artifact_path(conf, v_key),
                    "cover_storage_key": c_key,
                    "cover_sha256": c_sha,
                    "captions_storage_key": cap_key,
                    "captions_sha256": cap_sha,
                    "base_qa": rendered["qa"],
                }
                render_cache[fp] = media
        else:
            media = render_cache[base_fp]

        meta = _default_target_metadata(job, version, target)
        meta_hash = digest(meta)
        qa = validate_variant_against_profile(
            media["path"],
            prof_snap,
            metadata=meta,
            base_qa=media["base_qa"],
            speech_expected=speech_expected,
        )
        # Preserve job-level publication blockers (e.g. unverified claims)
        blockers = list((version.qa or {}).get("publication_blockers") or [])
        if blockers:
            qa["publication_blockers"] = blockers
            qa["publish_eligible"] = False

        measured = qa.get("measured") or {}
        passed = bool(qa.get("passed"))
        publish_ok = bool(qa.get("publish_eligible")) and not target.export_only and bool(target.publish_account_id)
        if not passed:
            status = "qa_failed"
        elif target.export_only or not target.publish_account_id:
            status = "export_only"
        else:
            status = "ready_for_approval"

        variant = DeliveryVariant(
            id=uid(),
            workspace_id=job.workspace_id,
            delivery_set_id=dset.id,
            job_id=job.id,
            source_version_id=version.id,
            target_id=target.id,
            platform=str(prof_snap.get("platform") or "legacy"),
            surface=str(prof_snap.get("surface") or "legacy_9x16"),
            account_id=target.publish_account_id,
            profile_snapshot_hash=target.profile_snapshot_hash,
            adaptation_strategy=strategy,
            render_fingerprint=fp,
            storage_key=media["storage_key"],
            media_sha256=media["media_sha256"],
            cover_storage_key=media["cover_storage_key"],
            cover_sha256=media["cover_sha256"],
            captions_storage_key=media["captions_storage_key"],
            captions_sha256=media["captions_sha256"],
            width=int(measured.get("width") or tw),
            height=int(measured.get("height") or th),
            fps=float(measured.get("fps") or tfps),
            codec=str(measured.get("codec") or base_codec),
            duration_ms=int(measured.get("duration_ms") or 0),
            file_size=int(measured.get("file_size") or media["file_size"]),
            audio_attributes={
                "channels": measured.get("audio_channels"),
                "sample_rate": measured.get("audio_sample_rate"),
                "codec": measured.get("audio_codec"),
            },
            qa_json=qa,
            metadata_json=meta,
            metadata_sha256=meta_hash,
            publish_eligible=publish_ok,
            status=status,
            created_at=now(),
            updated_at=now(),
        )
        created.append(variant)
    return created


def _save_delivery_variants(session, dset, version, targets, existing, created):
    if not created:
        return dset
    by_target = {target.id: target for target in targets}
    session.add_all(created)
    for row in created:
        target = by_target[row.target_id]
        target.status, target.updated_at = row.status, now()
    entries = [
        {
            "variant_id": row.id, "target_id": row.target_id, "platform": row.platform, "surface": row.surface,
            "profile_snapshot_hash": row.profile_snapshot_hash, "adaptation_strategy": row.adaptation_strategy,
            "render_fingerprint": row.render_fingerprint, "media_sha256": row.media_sha256,
            "metadata_sha256": row.metadata_sha256, "width": row.width, "height": row.height,
            "qa_passed": bool((row.qa_json or {}).get("passed")),
        }
        for row in sorted(existing + created, key=lambda row: by_target[row.target_id].selection_order)
    ]
    manifest = {
        "schema_version": "1.0.0", "job_id": dset.job_id, "source_version_id": version.id,
        "source_version_sha256": version.sha256, "set_number": dset.set_number, "variants": entries,
        "unique_media_hashes": sorted({entry["media_sha256"] for entry in entries}),
    }
    dset.manifest_json = manifest
    dset.manifest_sha256 = digest(manifest)
    dset.status = "qa_failed" if any(not entry["qa_passed"] for entry in entries) else "ready_for_approval"
    session.flush()
    return dset


DELIVERY_OPERATION = "materialize_delivery"
DELIVERY_LEASE_SECONDS = 120


def queue_delivery_materialization(session, job, version, *, retry=False):
    lock_row(session, Job, job.id)
    row = session.scalar(select(OutboxMessage).where(
        OutboxMessage.workspace_id == job.workspace_id,
        OutboxMessage.operation_type == DELIVERY_OPERATION,
        OutboxMessage.idempotency_key == version.id,
    ).with_for_update())
    if row is None:
        payload = {"job_id": job.id, "version_id": version.id, "source_sha256": version.sha256}
        row = OutboxMessage(
            workspace_id=job.workspace_id, aggregate_id=job.id, idempotency_key=version.id,
            operation_type=DELIVERY_OPERATION, payload=payload, payload_hash=digest(payload), status="pending",
        )
        session.add(row)
        session.flush()
    elif retry and row.status in {"failed", "completed"}:
        row.status, row.attempts, row.error, row.next_at = "pending", 0, None, now()
    return row


def process_pending_delivery(conf):
    lease = uid()
    with db(conf, write=True) as session:
        message = session.scalar(with_skip_locked(select(OutboxMessage).where(
            OutboxMessage.operation_type == DELIVERY_OPERATION,
            OutboxMessage.status.in_(("pending", "dispatching")),
            OutboxMessage.next_at <= now(),
            or_(OutboxMessage.lease_until.is_(None), OutboxMessage.lease_until <= now()),
        ).order_by(OutboxMessage.next_at, OutboxMessage.created_at).limit(1), session))
        if message is None:
            return False
        message.status = "dispatching"
        message.attempts += 1
        message.lease_owner = lease
        message.lease_until = (utcnow() + timedelta(seconds=DELIVERY_LEASE_SECONDS)).isoformat()
        message.updated_at = now()
    stop = Event()
    heartbeat = Thread(target=_heartbeat_delivery, args=(conf, message.id, lease, stop), daemon=True)
    heartbeat.start()
    keys = []
    committed = False
    try:
        with db(conf, write=True) as session:
            job = lock_row(session, Job, message.aggregate_id)
            version = session.get(Version, message.payload["version_id"])
            if (job is None or version is None or job.active_version_id != version.id
                    or version.sha256 != message.payload["source_sha256"]):
                raise Error("DELIVERY_VERSION_STALE", "The source version changed before delivery preparation.")
            targets, artifacts, dset, existing = _delivery_inputs(session, job, version)
        created = _build_delivery_variants(conf, job, version, targets, artifacts, dset, existing, True, keys)
        with db(conf, write=True) as session:
            job = lock_row(session, Job, job.id)
            owned = lock_row(session, OutboxMessage, message.id)
            if owned.lease_owner != lease or (owned.lease_until or "") <= now():
                return True
            if job.active_version_id != version.id:
                raise Error("DELIVERY_VERSION_STALE", "A newer video version replaced this delivery request.")
            by_id = {target.id for target in targets}
            current_targets = list(session.scalars(select(ProductionTarget).where(ProductionTarget.id.in_(by_id))))
            _save_delivery_variants(session, session.get(DeliverySet, dset.id), version, current_targets, existing, created)
            owned.status, owned.error, owned.updated_at = "completed", None, now()
            owned.lease_owner = owned.lease_until = None
        committed = True
    except (Error, OSError, RuntimeError, SubprocessError, ValueError) as problem:
        with db(conf, write=True) as session:
            owned = lock_row(session, OutboxMessage, message.id)
            if owned.lease_owner == lease:
                code = getattr(problem, "code", "DELIVERY_PREPARATION_FAILED")
                owned.status = "canceled" if code == "DELIVERY_VERSION_STALE" else "failed"
                owned.error = {"code": code, "message": "Delivery preparation did not complete. Inspect the source and retry."}
                owned.lease_owner = owned.lease_until = None
                owned.updated_at = now()
    finally:
        stop.set()
        heartbeat.join(timeout=2)
        if not committed:
            for key in keys:
                artifact_path(conf, key).unlink(missing_ok=True)
    return True


def _heartbeat_delivery(conf, message_id, lease, stop):
    while not stop.wait(DELIVERY_LEASE_SECONDS / 3):
        with db(conf, write=True) as session:
            message = lock_row(session, OutboxMessage, message_id)
            if message is None or message.lease_owner != lease or (message.lease_until or "") <= now():
                return
            message.lease_until = (utcnow() + timedelta(seconds=DELIVERY_LEASE_SECONDS)).isoformat()


def variant_dict(session, row: DeliveryVariant, *, conf=None) -> dict[str, Any]:
    from .db import JobIdeaLink, ReleaseReservation
    from .distribution import publication_projection
    from .release_reservations import reservation_dict

    link = session.scalar(select(JobIdeaLink).where(JobIdeaLink.job_id == row.job_id))
    slot = session.scalar(select(ReleaseReservation).where(
        ReleaseReservation.workspace_id == row.workspace_id,
        ReleaseReservation.variant_id == row.id,
        ReleaseReservation.account_id == row.account_id,
        ReleaseReservation.campaign_id == link.campaign_id,
        ((ReleaseReservation.status == "held") & (ReleaseReservation.expires_at > now())) |
        ((ReleaseReservation.status == "consumed") & (row.status == "scheduled")),
    ).order_by(ReleaseReservation.created_at.desc())) if link else None
    target = session.get(ProductionTarget, row.target_id)
    account = session.get(Account, row.account_id) if row.account_id else None
    approvals = list(
        session.scalars(
            select(DeliveryApproval)
            .where(DeliveryApproval.variant_id == row.id)
            .order_by(DeliveryApproval.created_at.desc())
        )
    )
    pubs = list(
        session.scalars(
            select(Publication)
            .where(Publication.delivery_variant_id == row.id)
            .order_by(Publication.created_at.desc())
        )
    )
    return {
        "id": row.id,
        "delivery_set_id": row.delivery_set_id,
        "campaign_id": link.campaign_id if link else None,
        "reservation": reservation_dict(slot) if slot else None,
        "job_id": row.job_id,
        "source_version_id": row.source_version_id,
        "target_id": row.target_id,
        "platform": row.platform,
        "surface": row.surface,
        "account_id": row.account_id,
        "account_name": account.name if account else None,
        "account_status": account.status if account else None,
        "export_only": bool(target.export_only) if target else (row.account_id is None),
        "profile_id": target.platform_profile_id if target else None,
        "profile_snapshot_hash": row.profile_snapshot_hash,
        "safe_zone_rules": (target.profile_snapshot or {}).get("safe_zone_rules") if target else None,
        "adaptation_strategy": row.adaptation_strategy,
        "render_fingerprint": row.render_fingerprint,
        "media_sha256": row.media_sha256,
        "width": row.width,
        "height": row.height,
        "fps": row.fps,
        "codec": row.codec,
        "duration_ms": row.duration_ms,
        "file_size": row.file_size,
        "audio_attributes": row.audio_attributes,
        "qa": row.qa_json,
        "metadata": row.metadata_json,
        "metadata_sha256": row.metadata_sha256,
        "publish_eligible": row.publish_eligible,
        "status": row.status,
        "preview_url": f"/api/v1/deliveries/{row.id}/media",
        "download_url": f"/api/v1/deliveries/{row.id}/media?download=1",
        "cover_sha256": row.cover_sha256,
        "cover_url": f"/api/v1/deliveries/{row.id}/cover" if row.cover_storage_key else None,
        "captions_url": f"/api/v1/deliveries/{row.id}/captions" if row.captions_storage_key else None,
        "urls": {
            "media": f"/api/v1/deliveries/{row.id}/media",
            "download": f"/api/v1/deliveries/{row.id}/media?download=1",
            "cover": f"/api/v1/deliveries/{row.id}/cover" if row.cover_storage_key else None,
            "captions": f"/api/v1/deliveries/{row.id}/captions" if row.captions_storage_key else None,
        },
        "approvals": [
            {
                "id": a.id,
                "decision": a.decision,
                "reviewer_id": a.reviewer_id,
                "asset_hash": a.asset_hash,
                "metadata_hash": a.metadata_hash,
                "account_id": a.account_id,
                "revoked_at": a.revoked_at,
                "created_at": a.created_at,
            }
            for a in approvals
        ],
        "publications": [
            {
                "id": p.id,
                "status": p.status,
                "account_id": p.account_id,
                "scheduled_at": p.scheduled_at,
                "remote_post_id": p.remote_post_id,
                "remote_url": p.remote_url,
                "error": p.error,
                "created_at": p.created_at,
                **(publication_projection(session, conf, p, destination)
                   if conf and p.workspace_id == row.workspace_id
                   and (destination := session.get(Account, p.account_id))
                   and destination.workspace_id == row.workspace_id else {}),
            }
            for p in pubs
        ],
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def list_job_deliveries(session, workspace_id: str, job_id: str, *, conf=None) -> dict[str, Any]:
    job = scoped(session, Job, job_id, workspace_id)
    plan = session.scalar(select(OutputPlan).where(OutputPlan.job_id == job.id))
    dsets = list(
        session.scalars(
            select(DeliverySet).where(DeliverySet.job_id == job.id).order_by(DeliverySet.set_number.desc())
        )
    )
    variants = list(
        session.scalars(
            select(DeliveryVariant).where(DeliveryVariant.job_id == job.id).order_by(DeliveryVariant.created_at)
        )
    )
    operation = session.scalar(select(OutboxMessage).where(
        OutboxMessage.workspace_id == workspace_id,
        OutboxMessage.operation_type == DELIVERY_OPERATION,
        OutboxMessage.idempotency_key == job.active_version_id,
    )) if job.active_version_id else None
    return {
        "job_id": job.id,
        "active_version_id": job.active_version_id,
        "materialization": {
            "status": operation.status, "attempts": operation.attempts, "error": operation.error,
        } if operation else None,
        "output_plan": {
            "id": plan.id,
            "immutable_digest": plan.immutable_digest,
            "plan": plan.plan_json,
        }
        if plan
        else None,
        "delivery_sets": [
            {
                "id": s.id,
                "source_version_id": s.source_version_id,
                "set_number": s.set_number,
                "manifest_sha256": s.manifest_sha256,
                "manifest": s.manifest_json,
                "status": s.status,
                "created_at": s.created_at,
            }
            for s in dsets
        ],
        "variants": [variant_dict(session, v, conf=conf) for v in variants],
    }


def revoke_variant_approvals(session, *, job_id: str, variant_ids: list[str] | None = None) -> None:
    if variant_ids is None:
        variant_ids = [
            v.id for v in session.scalars(select(DeliveryVariant).where(DeliveryVariant.job_id == job_id))
        ]
    if not variant_ids:
        return
    q = select(DeliveryApproval).where(
        DeliveryApproval.variant_id.in_(variant_ids),
        DeliveryApproval.decision == "approve",
        DeliveryApproval.revoked_at.is_(None),
    )
    for app_row in session.scalars(q):
        app_row.revoked_at = now()
    for pub in session.scalars(
        select(Publication).where(
            Publication.delivery_variant_id.in_(variant_ids),
            Publication.status.in_(["scheduled", "queued", "failed"]),
        )
    ):
        pub.status = "canceled"
        pub.error = "Delivery approval revoked."
        if pub.outbox_message_id and (outbox := session.get(OutboxMessage, pub.outbox_message_id)):
            outbox.status, outbox.updated_at = "canceled", now()


def approve_delivery_variant(
    session,
    conf,
    *,
    variant: DeliveryVariant,
    actor,
    asset_hash: str,
    metadata: dict[str, Any] | None,
    metadata_sha256: str | None,
    account_id: str | None,
    confirm_publish_policy: bool,
    comments: str,
    idempotency_key: str,
    cover_sha256: str | None = None,
) -> DeliveryApproval:
    lock_workspace(session, variant.workspace_id)
    variant = lock_row(session, DeliveryVariant, variant.id)
    from .campaign_cover import check_source, read_cover
    from .db import JobIdeaLink

    if (variant.platform == "youtube" and variant.surface == "standard"
            and session.scalar(select(JobIdeaLink.id).where(JobIdeaLink.job_id == variant.job_id))):
        if not cover_sha256 or cover_sha256 != variant.cover_sha256:
            raise Error("APPROVAL_STALE", "Review the current cover before approving.", 409)
        check_source(session, variant, variant.metadata_json or {})
        read_cover(conf, variant.cover_storage_key, cover_sha256)
    req_hash = digest(
        {
            "variant_id": variant.id,
            "asset_hash": asset_hash,
            **({"cover_sha256": cover_sha256} if cover_sha256 else {}),
            "metadata": metadata,
            "metadata_sha256": metadata_sha256,
            "account_id": account_id,
            "confirm": confirm_publish_policy,
            "comments": comments,
        }
    )
    past = session.scalar(
        select(DeliveryApproval).where(
            DeliveryApproval.variant_id == variant.id,
            DeliveryApproval.idempotency_key == idempotency_key,
        )
    )
    if past is not None:
        if past.request_hash != req_hash or past.reviewer_id != actor.id:
            raise Error("IDEMPOTENCY_CONFLICT", "This approval key belongs to another decision.")
        return past

    from .demo_evidence import check_variant_recording

    check_variant_recording(session, conf, variant)
    ensure_variant_mutable(session, variant.id)
    if not confirm_publish_policy:
        raise Error("APPROVAL_REQUIRED", "Confirm the release policy and exact deliverable hashes.", 422)
    if not compare_digest(variant.media_sha256, asset_hash):
        raise Error("APPROVAL_STALE", "Deliverable media hash changed. Preview the current variant.", 409)

    media_path = artifact_path(conf, variant.storage_key)
    if not media_path.is_file() or not compare_digest(file_hash(media_path), variant.media_sha256):
        raise Error("APPROVAL_STALE", "Stored media bytes no longer match the variant hash.", 409)
    if not (variant.qa_json or {}).get("passed"):
        raise Error("QA_FAILED", "Variant failed technical platform QA and cannot be approved.", 409)
    if (variant.qa_json or {}).get("publication_blockers"):
        raise Error("POLICY_BLOCKED", "Variant has unresolved source or rights blockers.", 409)

    effective_meta = dict(variant.metadata_json or {})
    if metadata:
        if "campaign_cover_asset" in metadata and metadata["campaign_cover_asset"] != effective_meta.get("campaign_cover_asset"):
            raise Error("INVALID_COVER", "Select a saved image through the cover picker.", 422)
        effective_meta.update({k: v for k, v in metadata.items() if v is not None})
        # Re-validate metadata against frozen profile snapshot
        target = session.get(ProductionTarget, variant.target_id)
        prof_snap = target.profile_snapshot if target else {}
        acct_req = (prof_snap or {}).get("account_requirements") or {}
        allowed_priv = acct_req.get("privacy_options")
        if effective_meta.get("privacy") and allowed_priv and effective_meta["privacy"] not in allowed_priv:
            raise Error(
                "PLATFORM_CONSTRAINT_VIOLATION",
                f"{variant.platform}/{variant.surface} does not allow '{effective_meta['privacy']}' privacy.",
                422,
            )
    effective_meta_hash = digest(effective_meta)
    if metadata_sha256 and not compare_digest(effective_meta_hash, metadata_sha256):
        raise Error("APPROVAL_STALE", "Submitted metadata digest does not match.", 409)

    effective_account_id = account_id if account_id is not None else variant.account_id
    if effective_account_id:
        acc = scoped(session, Account, effective_account_id, variant.workspace_id)
        if acc.platform != variant.platform or acc.status != "ready":
            raise Error("PUBLISH_ACCOUNT_INVALID", "Selected publishing account is not ready for this platform.", 422)

    from .release_reservations import guard_variant

    guard_variant(session, variant, effective_account_id, effective_meta, actor.id, "approve")
    # Revoke prior variant approvals if metadata or account changed
    if effective_meta_hash != variant.metadata_sha256 or effective_account_id != variant.account_id:
        revoke_variant_approvals(session, job_id=variant.job_id, variant_ids=[variant.id])
        variant.metadata_json = effective_meta
        variant.metadata_sha256 = effective_meta_hash
        variant.account_id = effective_account_id

    version = session.get(Version, variant.source_version_id)
    schedule_hash = digest({"scheduled_at": effective_meta.get("scheduled_at")})
    approval = DeliveryApproval(
        id=uid(),
        workspace_id=variant.workspace_id,
        delivery_set_id=variant.delivery_set_id,
        variant_id=variant.id,
        target_id=variant.target_id,
        account_id=effective_account_id,
        asset_hash=variant.media_sha256,
        metadata_hash=effective_meta_hash,
        source_version_hash=version.sha256 if version else variant.media_sha256,
        schedule_hash=schedule_hash,
        reviewer_id=actor.id,
        decision="approve",
        comments=comments,
        release=effective_meta | {"account_id": effective_account_id},
        idempotency_key=idempotency_key,
        request_hash=req_hash,
        created_at=now(),
    )
    session.add(approval)
    variant.status = "approved"
    variant.publish_eligible = bool((variant.qa_json or {}).get("passed")) and bool(effective_account_id)
    variant.updated_at = now()
    session.flush()

    # Update DeliverySet status
    dset = session.get(DeliverySet, variant.delivery_set_id)
    all_vars = list(session.scalars(select(DeliveryVariant).where(DeliveryVariant.delivery_set_id == dset.id)))
    publishable = [v for v in all_vars if v.account_id is not None]
    if publishable and all(v.status in {"approved", "scheduled", "uploading", "published"} for v in publishable):
        dset.status = "approved"
    elif any(v.status == "approved" for v in all_vars):
        dset.status = "partially_approved"

    audit(session, variant.workspace_id, actor.id, "delivery_variant.approved", variant.id, approval_id=approval.id)
    return approval


def enqueue_variant_publish(
    session,
    conf,
    *,
    variant: DeliveryVariant,
    actor,
    account_id: str | None,
    scheduled_at: str | None,
    idempotency_key: str,
    use_global_schedule: bool = False,
) -> tuple[Publication, OutboxMessage]:
    """Queue an independently idempotent Publication + OutboxMessage for a single approved DeliveryVariant."""
    spending.require_remote()
    lock_workspace(session, variant.workspace_id)
    ws = session.get(Workspace, variant.workspace_id)
    if (ws.settings or {}).get("paused"):
        raise Error("STUDIO_PAUSED", "Publication is paused by the workspace administrator.")

    from .workflow import guard_program_destination

    if variant.platform == "instagram":
        guard_program_destination(scoped(session, Job, variant.job_id, variant.workspace_id),
                                  variant.platform, variant.duration_ms)
    target_account_id = account_id or variant.account_id
    if not target_account_id:
        raise Error("PUBLISH_ACCOUNT_INVALID", "This deliverable is export-only and has no connected destination account.", 422)
    account = scoped(session, Account, target_account_id, variant.workspace_id)
    if account.platform != variant.platform or account.status != "ready":
        raise Error("PUBLISH_ACCOUNT_INVALID", "This destination account is disconnected or incompatible.", 422)

    if not (variant.qa_json or {}).get("passed") or (variant.qa_json or {}).get("publication_blockers"):
        raise Error("POLICY_BLOCKED", "Deliverable did not pass platform QA and rights policy.", 403)

    media_path = artifact_path(conf, variant.storage_key)
    if not media_path.is_file() or not compare_digest(file_hash(media_path), variant.media_sha256):
        raise Error("APPROVAL_STALE", "Stored media bytes no longer match the approved deliverable hash.", 409)

    if use_global_schedule or scheduled_at == "auto":
        from .scheduling import next_open_slot, resolve_format_class

        fmt_class = resolve_format_class(
            surface=variant.surface,
            width=variant.width,
            height=variant.height,
            explicit=account.default_format if account.default_format in {"shorts", "long_form"} else None,
        )
        computed_slot = next_open_slot(session, variant.workspace_id, account.id, fmt_class)
        if computed_slot is None:
            raise Error(
                "NO_OPEN_SCHEDULE_SLOT",
                f"No open {fmt_class.replace('_', '-')} release slot is available for this account in the next 30 days.",
                409,
            )
        scheduled_at = computed_slot

    schedule_hash = digest({"scheduled_at": scheduled_at})
    matching_approvals = [
        a
        for a in session.scalars(
            select(DeliveryApproval).where(
                DeliveryApproval.variant_id == variant.id,
                DeliveryApproval.asset_hash == variant.media_sha256,
                DeliveryApproval.metadata_hash == variant.metadata_sha256,
                DeliveryApproval.schedule_hash == schedule_hash,
                DeliveryApproval.decision == "approve",
                DeliveryApproval.revoked_at.is_(None),
            )
        )
        if a.account_id == account.id
    ]
    if not matching_approvals:
        raise Error("APPROVAL_STALE", "This deliverable, account, metadata, and schedule require valid human approval.", 403)

    fingerprint = digest(
        {
            "variant_id": variant.id,
            "account_id": account.id,
            "asset_hash": variant.media_sha256,
            "metadata_hash": variant.metadata_sha256,
            "scheduled_at": scheduled_at,
        }
    )
    existing_pub = session.scalar(
        select(Publication).where(Publication.workspace_id == variant.workspace_id, Publication.idempotency_key == idempotency_key)
    )
    if existing_pub is not None:
        if existing_pub.request_hash != fingerprint or existing_pub.user_id != actor.id:
            raise Error("IDEMPOTENCY_CONFLICT", "This publish idempotency key belongs to another request.")
        outbox = session.get(OutboxMessage, existing_pub.outbox_message_id) if existing_pub.outbox_message_id else None
        return existing_pub, outbox

    prior = session.scalar(
        select(Publication).where(
            Publication.workspace_id == variant.workspace_id,
            Publication.account_id == account.id,
            Publication.asset_hash == variant.media_sha256,
        )
    )
    if prior and (prior.status != "canceled" or prior.encrypted_upload or prior.remote_post_id):
        raise Error("DUPLICATE_RELEASE", "A release already exists for this exact media and destination account.")

    # Bridge to legacy Review so youtube.py/instagram.py _guard(authorize_release) works seamlessly
    from .db import Review

    job = session.get(Job, variant.job_id)
    version = session.get(Version, variant.source_version_id)
    approval = matching_approvals[0]
    from .release_reservations import guard_variant

    guard_variant(session, variant, account.id, variant.metadata_json, approval.reviewer_id, "enqueue")
    release_payload = {
        "title": (variant.metadata_json or {}).get("title") or "Untitled video",
        "caption": (variant.metadata_json or {}).get("caption") or "",
        "privacy": (variant.metadata_json or {}).get("privacy") or "private",
        "account_ids": [account.id],
        "made_for_kids": bool((variant.metadata_json or {}).get("made_for_kids", False)),
        "contains_synthetic_media": bool((variant.metadata_json or {}).get("contains_synthetic_media", True)),
        "scheduled_at": scheduled_at,
        "policy": "human-release-v1",
    }
    if ((job.config.get("production_profile") or {}).get("editorial_revision")
            and variant.platform == "youtube" and variant.surface == "standard"):
        if not variant.cover_storage_key or not variant.cover_sha256:
            raise Error("MISSING_COVER", "Approve a cover for this campaign master.", 422)
        release_payload["campaign_cover_sha256"] = variant.cover_sha256
    bridge_meta_hash = digest(release_payload)
    review_key = f"variant-bridge:{approval.id}:{account.id}"
    bridge_review = session.scalar(
        select(Review).where(Review.job_id == job.id, Review.idempotency_key == review_key)
    )
    if bridge_review is None:
        bridge_review = Review(
            id=uid(),
            job_id=job.id,
            version_id=version.id,
            workspace_id=variant.workspace_id,
            reviewer_id=approval.reviewer_id,
            decision="approve",
            asset_hash=variant.media_sha256,
            metadata_hash=bridge_meta_hash,
            release=release_payload,
            comments=approval.comments or "Scoped delivery variant approval",
            idempotency_key=review_key,
            request_hash=digest({"bridge": approval.id, "account": account.id}),
        )
        session.add(bridge_review)
        session.flush()

    pub = prior or Publication(
        id=uid(),
        workspace_id=variant.workspace_id,
        job_id=job.id,
        account_id=account.id,
        asset_hash=variant.media_sha256,
    )
    pub.version_id = version.id
    pub.review_id = bridge_review.id
    pub.delivery_variant_id = variant.id
    pub.metadata_hash = bridge_meta_hash
    pub.user_id = actor.id
    pub.idempotency_key = idempotency_key
    pub.request_hash = fingerprint
    pub.status = "scheduled" if scheduled_at else "queued"
    pub.scheduled_at = scheduled_at
    pub.next_at = scheduled_at or now()
    pub.error = None
    pub.release_snapshot = freeze_release(pub, account=account, review=bridge_review, variant=variant)
    session.add(pub)
    session.flush()

    outbox = OutboxMessage(
        id=uid(),
        workspace_id=variant.workspace_id,
        operation_type=f"publish_{account.platform}",
        aggregate_id=pub.id,
        idempotency_key=f"pub:{pub.id}:{digest(idempotency_key)}",
        payload_hash=fingerprint,
        payload={
            "publication_id": pub.id,
            "variant_id": variant.id,
            "account_id": account.id,
            "platform": account.platform,
            "asset_hash": variant.media_sha256,
            "metadata_hash": variant.metadata_sha256,
        },
        status="pending",
        attempts=0,
        next_at=pub.next_at,
        created_at=now(),
        updated_at=now(),
    )
    session.add(outbox)
    session.flush()
    pub.outbox_message_id = outbox.id
    variant.status = "scheduled" if scheduled_at else "uploading"
    variant.updated_at = now()
    job_event(
        session,
        job,
        f"Queued {variant.platform} ({variant.surface}) deliverable for publication.",
        variant_id=variant.id,
        publication_id=pub.id,
        outbox_id=outbox.id,
    )
    audit(session, variant.workspace_id, actor.id, "delivery_variant.publish_queued", variant.id, publication_id=pub.id)
    return pub, outbox
