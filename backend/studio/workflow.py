from hmac import compare_digest

from sqlalchemy import func, select

from .contracts import Error, Settings, digest, utcnow
from .db import Account, Artifact, Audit, Connection, Job, JobEvent, Publication, Review, Rule, Version, Workspace, now
from .providers import ProviderError, research_model, validate_managed_effort
from .storage import artifact_path, file_hash

STAGES = {"queued", "discovering", "researching", "scripting", "generating", "rendering", "qa"}
ACTIVE = STAGES | {"revision_requested", "cancellation_requested"}
FAILED = {"failed", "blocked_external"}
SENDING = {"dispatching", "uploading", "processing", "needs_reconciliation"}
MOVES = {
    "queued": {"discovering", "researching"},
    "discovering": {"researching"},
    "researching": {"scripting"},
    "scripting": {"generating"},
    "generating": {"rendering"},
    "rendering": {"qa", "generating"},
    "qa": {"awaiting_review"},
    "awaiting_review": {"approved", "rejected", "revision_requested"},
    "approved": {"awaiting_review", "rejected", "revision_requested"},
    "rejected": {"revision_requested"},
    "revision_requested": {"scripting", "cancellation_requested", "canceled"},
    "cancellation_requested": {"canceled"},
    "failed": ACTIVE,
    "blocked_external": ACTIVE,
}
MILESTONES = {
    "awaiting_review": "ready_for_review",
    "failed": "job_failed",
    "blocked_external": "job_blocked",
    "canceled": "job_canceled",
}


def scoped(session, model, identifier, workspace):
    row = session.get(model, identifier)
    if row is None or row.workspace_id != workspace:
        raise Error("NOT_FOUND", "That item was not found in this workspace.", 404)
    return row


def audit(session, workspace, actor, action, subject, **details):
    session.add(Audit(workspace_id=workspace, actor_id=actor, action=action, subject=subject, details=details))


def job_event(session, job, message, **details):
    session.add(JobEvent(job_id=job.id, status=job.status, message=message[:240], details=details))
    job.updated_at = now()


def transition(session, job, status, message, **details):
    allowed = MOVES.get(job.status, set())
    if job.status in ACTIVE:
        allowed = allowed | FAILED
    if job.status in STAGES:
        allowed = allowed | {"cancellation_requested", "canceled"}
    if status not in allowed:
        raise Error("INVALID_TRANSITION", f"The job cannot move from {job.status} to {status}.")
    job.status, job.next_at, job.step_attempt = status, now(), 0
    if status in MILESTONES:
        details.setdefault("notification_kind", MILESTONES[status])
    job_event(session, job, message, **details)


def require_budget(session, workspace, cost):
    settings = Settings.model_validate(session.get(Workspace, workspace).settings)
    if settings.paused:
        raise Error("STUDIO_PAUSED", "New work is paused by the workspace administrator.")
    today = utcnow().date().isoformat()
    reserved = session.scalar(
        select(func.coalesce(func.sum(Job.reserved), 0)).where(
            Job.workspace_id == workspace, (Job.created_at >= today) | Job.status.in_(ACTIVE)
        )
    )
    if reserved + cost > settings.max_daily_spend:
        raise Error("QUOTA_EXCEEDED", "The requested budget exceeds the workspace daily limit.")


def model_selection(session, workspace, data):
    preferences = Settings.model_validate(session.get(Workspace, workspace).settings).model_preferences
    selections = {}
    for stage in ("stage1", "stage2"):
        selected = data[stage].copy()
        preferred = getattr(preferences, stage)
        if preferred and not selected.get("connection_id") and selected["provider"] in ("auto", preferred.provider):
            selected["provider"] = preferred.provider
            selected["model"] = selected.get("model") or preferred.model
            if selected["model"] == preferred.model and selected.get("reasoning_effort") is None:
                selected["reasoning_effort"] = preferred.reasoning_effort
        selections[stage] = selected
    coding = selections["stage2"]
    research = selections["stage1"]
    try:
        if research["provider"] != "auto" and research.get("model") and research.get("reasoning_effort") is not None:
            research_model(research["provider"], {}, research["model"], research["reasoning_effort"])
        if coding.get("model") and coding.get("reasoning_effort") is not None:
            validate_managed_effort(coding["provider"], coding["model"], coding["reasoning_effort"])
    except ProviderError as error:
        raise Error(error.code, str(error), 422) from None
    return selections


def enqueue(session, workspace, user, request, key):
    data = request.model_dump(mode="json")
    if data["stage2"].get("reasoning_effort") is None:
        data["stage2"].pop("reasoning_effort", None)
    fingerprint = digest(data)
    past = session.scalar(select(Job).where(Job.workspace_id == workspace, Job.idempotency_key == key))
    if past:
        if past.request_hash != fingerprint or past.user_id != user:
            raise Error("IDEMPOTENCY_CONFLICT", "This request key has already been used.")
        return past
    selections = model_selection(session, workspace, data)
    require_budget(session, workspace, request.generation.max_cost)
    for target in request.stage3.destination_account_ids:
        scoped(session, Account, target, workspace)
    for selection, allowed in (
        (request.stage1, {"openai", "anthropic", "gemini"}),
        (request.stage2, {"openai_agents", "claude_managed"}),
    ):
        if selection.connection_id:
            row = scoped(session, Connection, selection.connection_id, workspace)
            if row.provider_id not in allowed or selection.provider not in ("auto", row.provider_id):
                raise Error("PROVIDER_MISMATCH", "The connection does not match the requested provider stage.", 422)
    if request.auto_rule_id:
        scoped(session, Rule, request.auto_rule_id, workspace)
    row = Job(
        workspace_id=workspace,
        user_id=user,
        idempotency_key=key,
        request_hash=fingerprint,
        topic=request.topic,
        status="queued",
        config=data,
        applied=request.applied() | {"model_selection": selections},
        priority=request.generation.priority,
        reserved=request.generation.max_cost,
    )
    session.add(row)
    session.flush()
    job_event(session, row, "Request accepted by the durable queue.", actor_id=user, entry_mode=request.entry_mode)
    audit(session, workspace, user, "video.requested", row.id)
    return row


def video_asset(session, config, version):
    item = session.scalar(select(Artifact).where(Artifact.version_id == version.id, Artifact.kind == "video"))
    if item is None or item.sha256 != version.sha256:
        raise Error("APPROVAL_STALE", "The approved version has no matching video.")
    path = artifact_path(config, item.storage_key)
    if not path.is_file() or not compare_digest(file_hash(path), version.sha256):
        raise Error("APPROVAL_STALE", "Stored bytes no longer match the immutable version.")
    return path


def revoke_reviews(session, job):
    if session.scalar(
        select(Publication.id).where(Publication.job_id == job.id, Publication.status.in_(SENDING)).limit(1)
    ):
        raise Error("RELEASE_IN_PROGRESS", "Reconcile the active destination before changing this version.")
    for item in session.scalars(
        select(Review).where(Review.job_id == job.id, Review.decision == "approve", Review.revoked_at.is_(None))
    ):
        item.revoked_at = now()
    for item in session.scalars(
        select(Publication).where(
            Publication.job_id == job.id, Publication.status.in_(["scheduled", "queued", "failed"])
        )
    ):
        item.status, item.error = "canceled", "The corresponding approval was revoked."


def valid_reviews(session, job, version, binding=None):
    query = select(Review).where(
        Review.job_id == job.id,
        Review.workspace_id == job.workspace_id,
        Review.version_id == version.id,
        Review.asset_hash == version.sha256,
        Review.decision == "approve",
        Review.revoked_at.is_(None),
    )
    if binding:
        query = query.where(Review.metadata_hash == binding)
    return [
        item
        for item in session.scalars(query.order_by(Review.created_at.desc()))
        if item.release and digest(item.release) == item.metadata_hash
    ]


def decide(session, config, job, actor, body, key):
    fingerprint = digest(body.model_dump(mode="json"))
    past = session.scalar(select(Review).where(Review.job_id == job.id, Review.idempotency_key == key))
    if past:
        if past.request_hash != fingerprint or past.reviewer_id != actor.id:
            raise Error("IDEMPOTENCY_CONFLICT", "This review key belongs to another decision.")
        return past
    version = session.get(Version, job.active_version_id) if job.active_version_id else None
    if (
        version is None
        or version.id != body.asset_version_id
        or not compare_digest(version.sha256, body.artifact_sha256)
    ):
        raise Error("APPROVAL_STALE", "Review the current immutable video version.")
    if job.status not in ("awaiting_review", "approved") and not (
        job.status == "rejected" and body.decision == "revision"
    ):
        raise Error("REVIEW_NOT_READY", "The job has no version available for this review decision.")
    release, binding = None, None
    if body.decision == "approve":
        if not (body.confirm_publish_policy and body.metadata):
            raise Error("APPROVAL_REQUIRED", "Confirm the release policy and exact metadata.", 422)
        if not version.qa.get("passed"):
            raise Error("QA_FAILED", "This version has no passing media QA.")
        video_asset(session, config, version)
        release = body.metadata.binding()
        binding = digest(release)
        if body.metadata_sha256 and not compare_digest(body.metadata_sha256, binding):
            raise Error("APPROVAL_STALE", "The metadata digest does not match the release.")
        for target in body.metadata.account_ids:
            if scoped(session, Account, target, job.workspace_id).status != "ready":
                raise Error("PUBLISH_ACCOUNT_INVALID", "A selected publication account needs reconnection.")
        if body.metadata.account_ids and version.qa.get("publication_blockers"):
            raise Error("POLICY_BLOCKED", "The current video has unresolved source or rights checks.")
        if any(item.metadata_hash != binding for item in valid_reviews(session, job, version)):
            revoke_reviews(session, job)
            if job.status == "approved":
                transition(session, job, "awaiting_review", "Release metadata changed. Prior approval revoked.")
    else:
        if not body.comments:
            raise Error("REVIEW_REASON_REQUIRED", "Add feedback to reject or revise this version.", 422)
        revoke_reviews(session, job)
        if body.decision == "revision":
            if set(body.scene_ids) - {s["id"] for s in version.spec["scenes"]}:
                raise Error("SCENE_NOT_FOUND", "Choose scenes from the current version.", 422)
            require_budget(session, job.workspace_id, job.config["generation"]["max_cost"])
            job.reserved += job.config["generation"]["max_cost"]
            job.revision = {"version_id": version.id, "scene_ids": body.scene_ids, "comments": body.comments}
            job.remote_id = job.attempt_ref = job.stage2_connection = job.stage2_connection_hash = None
            job.dispatch_attempted = False
    item = Review(
        job_id=job.id,
        workspace_id=job.workspace_id,
        version_id=version.id,
        reviewer_id=actor.id,
        decision=body.decision,
        asset_hash=version.sha256,
        metadata_hash=binding,
        release=release,
        comments=body.comments,
        idempotency_key=key,
        request_hash=fingerprint,
    )
    session.add(item)
    session.flush()
    if body.decision == "approve":
        dual = session.get(Workspace, job.workspace_id).settings.get("dual_approval")
        approved = {review.reviewer_id for review in valid_reviews(session, job, version, binding)}
        if len(approved) >= (2 if dual else 1) and job.status != "approved":
            transition(session, job, "approved", "Required reviewers approved this exact version.", review_id=item.id)
        else:
            job_event(session, job, "An authorized reviewer signed this version.", review_id=item.id)
    else:
        transition(
            session,
            job,
            "revision_requested" if body.decision == "revision" else "rejected",
            "Review feedback saved. Prior approval revoked.",
            review_id=item.id,
        )
    audit(session, job.workspace_id, actor.id, f"review.{body.decision}", version.id, review_id=item.id)
    return item


def authorize_release(session, config, job, account, scheduled_at, publication=None):
    settings = session.get(Workspace, job.workspace_id).settings
    if settings.get("paused"):
        raise Error("STUDIO_PAUSED", "Publication is paused by the workspace administrator.")
    if job.status != "approved" or not job.active_version_id:
        raise Error("APPROVAL_REQUIRED", "An authorized review of the current version is required.", 403)
    version = session.get(Version, job.active_version_id)
    if version is None or version.qa.get("publication_blockers") or not version.qa.get("passed"):
        raise Error("POLICY_BLOCKED", "The current version did not pass publication policy.")
    if account.workspace_id != job.workspace_id or account.status != "ready" or account.platform not in {"youtube", "instagram"}:
        raise Error("PUBLISH_ACCOUNT_INVALID", "This destination is disconnected or unsupported.")
    candidates = valid_reviews(session, job, version, publication.metadata_hash if publication else None)
    matching = [
        item
        for item in candidates
        if account.id in item.release.get("account_ids", []) and item.release.get("scheduled_at") == scheduled_at
    ]
    if len({r.reviewer_id for r in matching}) < (2 if settings.get("dual_approval") else 1):
        raise Error("APPROVAL_STALE", "The version, account and publication time need matching approval.", 403)
    if publication and (
        publication.asset_hash != version.sha256
        or publication.version_id != version.id
        or not any(item.id == publication.review_id for item in matching)
    ):
        raise Error("APPROVAL_STALE", "The queued publication's approval is no longer valid.", 403)
    return version, matching[0], video_asset(session, config, version)


def enqueue_publication(session, config, actor, body, key):
    fingerprint = digest(body.model_dump(mode="json"))
    existing = session.scalar(
        select(Publication).where(Publication.workspace_id == actor.workspace_id, Publication.idempotency_key == key)
    )
    if existing:
        if existing.request_hash != fingerprint or existing.user_id != actor.id:
            raise Error("IDEMPOTENCY_CONFLICT", "This request key belongs to another publication.")
        return existing
    job = scoped(session, Job, body.job_id, actor.workspace_id)
    account = scoped(session, Account, body.account_id, actor.workspace_id)
    scheduled = body.model_dump(mode="json")["scheduled_at"]
    version, approval, _ = authorize_release(session, config, job, account, scheduled)
    prior = session.scalar(
        select(Publication).where(
            Publication.workspace_id == actor.workspace_id,
            Publication.account_id == account.id,
            Publication.asset_hash == version.sha256,
        )
    )
    if prior and (prior.status != "canceled" or prior.encrypted_upload or prior.remote_post_id):
        raise Error("DUPLICATE_RELEASE", "A release record already exists for these exact bytes and destination.")
    row = prior or Publication(
        workspace_id=job.workspace_id, job_id=job.id, account_id=account.id, asset_hash=version.sha256
    )
    row.version_id, row.review_id, row.metadata_hash = version.id, approval.id, approval.metadata_hash
    row.user_id, row.idempotency_key, row.request_hash = actor.id, key, fingerprint
    row.status, row.scheduled_at, row.error = ("scheduled" if scheduled else "queued"), scheduled, None
    row.next_at = body.scheduled_at.isoformat() if body.scheduled_at else now()
    session.add(row)
    session.flush()
    audit(session, job.workspace_id, actor.id, "publication.requested", row.id, account_id=account.id)
    return row
